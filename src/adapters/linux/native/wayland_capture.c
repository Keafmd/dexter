#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <pipewire/pipewire.h>
#include <spa/buffer/meta.h>
#include <spa/debug/types.h>
#include <spa/param/video/format-utils.h>
#include <spa/param/video/type-info.h>
#include <spa/utils/result.h>

#if !defined(__BYTE_ORDER__) || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "the capture child writes little-endian records and needs a little-endian host"
#endif

#define PROGRAM "dexter-wayland-capture"
#define PROTOCOL_VERSION 1u
#define KIND_FRAME 1u
#define KIND_CURSOR 2u
#define STATE_UNKNOWN 0u
#define STATE_ON_DISPLAY 1u
#define STATE_OFF_DISPLAY 2u
#define HEADER_SIZE 72
#define REQUEST_LINE_MAX 16
#define FIRST_FREE_DESCRIPTOR 3
#define CURSOR_META_SIZE(w, h) (sizeof(struct spa_meta_cursor) + sizeof(struct spa_meta_bitmap) + (size_t)(w) * (h) * 4)
#define CURSOR_BITMAP_DEFAULT 64
#define CURSOR_BITMAP_MAX 512

struct held_frame {
    struct pw_buffer *buffer;
    uint8_t *copy;
    size_t copy_capacity;
    const uint8_t *pixels;
    size_t length;
    uint32_t width;
    uint32_t height;
    uint32_t stride;
    uint32_t format;
    uint64_t sequence;
    uint64_t at_ns;
};

struct app {
    struct pw_main_loop *loop;
    struct pw_context *context;
    struct pw_core *core;
    struct pw_stream *stream;
    struct spa_hook core_listener;
    struct spa_hook stream_listener;
    struct spa_source *stdin_source;
    struct spa_video_info_raw format;
    bool has_format;
    uint32_t stride;
    struct held_frame held;
    uint64_t sequence;
    double cursor_x;
    double cursor_y;
    uint32_t cursor_state;
    uint64_t cursor_at_ns;
    char line[REQUEST_LINE_MAX];
    size_t line_length;
    bool pending_frame;
    int exit_code;
};

static void fail(const char *format, ...) __attribute__((noreturn, format(printf, 1, 2)));

static void fail(const char *format, ...)
{
    va_list arguments;
    fprintf(stderr, PROGRAM ": ");
    va_start(arguments, format);
    vfprintf(stderr, format, arguments);
    va_end(arguments);
    fputc('\n', stderr);
    exit(1);
}

static uint64_t monotonic_ns(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0)
        fail("clock_gettime failed: %s", strerror(errno));
    return (uint64_t)now.tv_sec * 1000000000ull + (uint64_t)now.tv_nsec;
}

static void put_u32(uint8_t *out, uint32_t value)
{
    memcpy(out, &value, sizeof value);
}

static void put_u64(uint8_t *out, uint64_t value)
{
    memcpy(out, &value, sizeof value);
}

static void put_f64(uint8_t *out, double value)
{
    memcpy(out, &value, sizeof value);
}

static void write_all(const void *data, size_t length)
{
    const uint8_t *cursor = data;
    while (length > 0) {
        ssize_t written = write(STDOUT_FILENO, cursor, length);
        if (written < 0) {
            if (errno == EINTR)
                continue;
            if (errno == EAGAIN) {
                struct pollfd wait = {.fd = STDOUT_FILENO, .events = POLLOUT};
                if (poll(&wait, 1, -1) < 0 && errno != EINTR)
                    fail("poll on the reply pipe failed: %s", strerror(errno));
                continue;
            }
            fail("writing a reply failed: %s", strerror(errno));
        }
        cursor += written;
        length -= (size_t)written;
    }
}

static void write_record(
    uint32_t kind, uint64_t sequence, uint64_t at_ns, uint32_t width, uint32_t height, uint32_t stride,
    uint32_t format, double x, double y, uint32_t state, const uint8_t *payload, size_t payload_length)
{
    uint8_t header[HEADER_SIZE];
    memcpy(header, "DXWC", 4);
    put_u32(header + 4, PROTOCOL_VERSION);
    put_u32(header + 8, kind);
    put_u64(header + 12, sequence);
    put_u64(header + 20, at_ns);
    put_u32(header + 28, width);
    put_u32(header + 32, height);
    put_u32(header + 36, stride);
    put_u32(header + 40, format);
    put_f64(header + 44, x);
    put_f64(header + 52, y);
    put_u32(header + 60, state);
    put_u64(header + 64, payload_length);
    write_all(header, sizeof header);
    if (payload_length > 0)
        write_all(payload, payload_length);
}

static uint32_t bytes_per_pixel(uint32_t format)
{
    switch (format) {
    case SPA_VIDEO_FORMAT_BGRx:
    case SPA_VIDEO_FORMAT_BGRA:
    case SPA_VIDEO_FORMAT_RGBx:
    case SPA_VIDEO_FORMAT_RGBA:
        return 4;
    case SPA_VIDEO_FORMAT_RGB:
    case SPA_VIDEO_FORMAT_BGR:
        return 3;
    default:
        return 0;
    }
}

static void answer_frame(struct app *app)
{
    const struct held_frame *held = &app->held;
    write_record(
        KIND_FRAME, held->sequence, held->at_ns, held->width, held->height, held->stride, held->format,
        app->cursor_x, app->cursor_y, app->cursor_state, held->pixels, held->length);
}

static void answer_cursor(struct app *app)
{
    uint32_t width = app->has_format ? app->format.size.width : 0;
    uint32_t height = app->has_format ? app->format.size.height : 0;
    uint32_t format = app->has_format ? app->format.format : 0;
    write_record(
        KIND_CURSOR, app->sequence, app->cursor_at_ns, width, height, app->stride, format, app->cursor_x,
        app->cursor_y, app->cursor_state, NULL, 0);
}

static void process_requests(struct app *app);

static void set_input_enabled(struct app *app, bool enabled)
{
    pw_loop_update_io(pw_main_loop_get_loop(app->loop), app->stdin_source, enabled ? SPA_IO_IN : 0);
}

static void handle_line(struct app *app, const char *line, size_t length)
{
    if (length == 5 && memcmp(line, "frame", 5) == 0) {
        if (app->held.pixels == NULL) {
            app->pending_frame = true;
            set_input_enabled(app, false);
            return;
        }
        answer_frame(app);
        return;
    }
    if (length == 6 && memcmp(line, "cursor", 6) == 0) {
        answer_cursor(app);
        return;
    }
    fail("unknown request, expected frame or cursor");
}

static void process_requests(struct app *app)
{
    while (!app->pending_frame) {
        char *newline = memchr(app->line, '\n', app->line_length);
        if (newline == NULL) {
            if (app->line_length == sizeof app->line)
                fail("request line is too long");
            return;
        }
        size_t length = (size_t)(newline - app->line);
        handle_line(app, app->line, length);
        size_t consumed = length + 1;
        memmove(app->line, app->line + consumed, app->line_length - consumed);
        app->line_length -= consumed;
    }
}

static void on_stdin(void *data, int fd, uint32_t mask)
{
    struct app *app = data;
    (void)mask;
    ssize_t count = read(fd, app->line + app->line_length, sizeof app->line - app->line_length);
    if (count < 0) {
        if (errno == EINTR || errno == EAGAIN)
            return;
        fail("reading a request failed: %s", strerror(errno));
    }
    if (count == 0) {
        app->exit_code = 0;
        pw_main_loop_quit(app->loop);
        return;
    }
    app->line_length += (size_t)count;
    process_requests(app);
}

static void release_held(struct app *app)
{
    if (app->held.buffer != NULL) {
        pw_stream_queue_buffer(app->stream, app->held.buffer);
        app->held.buffer = NULL;
    }
}

static void on_remove_buffer(void *data, struct pw_buffer *buffer)
{
    struct app *app = data;
    struct held_frame *held = &app->held;
    if (held->buffer != buffer)
        return;
    if (held->copy_capacity < held->length) {
        uint8_t *grown = realloc(held->copy, held->length);
        if (grown == NULL)
            fail("out of memory keeping the latest frame");
        held->copy = grown;
        held->copy_capacity = held->length;
    }
    memcpy(held->copy, held->pixels, held->length);
    held->pixels = held->copy;
    held->buffer = NULL;
}

static void read_cursor(struct app *app, struct spa_buffer *buffer)
{
    struct spa_meta_cursor *cursor = spa_buffer_find_meta_data(buffer, SPA_META_Cursor, sizeof(*cursor));
    if (cursor == NULL)
        return;
    app->cursor_at_ns = monotonic_ns();
    if (!spa_meta_cursor_is_valid(cursor)) {
        app->cursor_state = STATE_OFF_DISPLAY;
        return;
    }
    app->cursor_x = cursor->position.x;
    app->cursor_y = cursor->position.y;
    bool inside = app->has_format && cursor->position.x >= 0 && cursor->position.y >= 0 &&
                  (uint32_t)cursor->position.x < app->format.size.width &&
                  (uint32_t)cursor->position.y < app->format.size.height;
    app->cursor_state = inside ? STATE_ON_DISPLAY : STATE_OFF_DISPLAY;
}

static bool carries_image(struct app *app, struct pw_buffer *buffer)
{
    struct spa_buffer *spa = buffer->buffer;
    struct spa_meta_header *header = spa_buffer_find_meta_data(spa, SPA_META_Header, sizeof(*header));
    if (header != NULL && (header->flags & SPA_META_HEADER_FLAG_CORRUPTED))
        return false;
    if (spa->n_datas < 1)
        return false;
    struct spa_data *plane = &spa->datas[0];
    if (plane->data == NULL || plane->chunk == NULL || plane->chunk->size == 0)
        return false;
    if (plane->chunk->flags & SPA_CHUNK_FLAG_CORRUPTED)
        return false;
    return app->has_format;
}

static void keep_image(struct app *app, struct pw_buffer *buffer)
{
    struct spa_data *plane = &buffer->buffer->datas[0];
    uint32_t width = app->format.size.width;
    uint32_t height = app->format.size.height;
    uint32_t stride = plane->chunk->stride > 0 ? (uint32_t)plane->chunk->stride : app->stride;
    size_t length = (size_t)stride * height;
    uint32_t offset = plane->chunk->offset % plane->maxsize;
    if (plane->chunk->size < length || plane->maxsize - offset < length)
        fail("a frame holds %u bytes but %ux%u at stride %u needs %zu", plane->chunk->size, width, height, stride, length);
    release_held(app);
    app->sequence += 1;
    app->held.buffer = buffer;
    app->held.pixels = (const uint8_t *)plane->data + offset;
    app->held.length = length;
    app->held.width = width;
    app->held.height = height;
    app->held.stride = stride;
    app->held.format = app->format.format;
    app->held.sequence = app->sequence;
    app->held.at_ns = monotonic_ns();
}

static void on_process(void *data)
{
    struct app *app = data;
    struct pw_buffer *buffer;
    bool gained_image = false;
    while ((buffer = pw_stream_dequeue_buffer(app->stream)) != NULL) {
        read_cursor(app, buffer->buffer);
        if (carries_image(app, buffer)) {
            keep_image(app, buffer);
            gained_image = true;
        } else {
            pw_stream_queue_buffer(app->stream, buffer);
        }
    }
    if (gained_image && app->pending_frame) {
        app->pending_frame = false;
        answer_frame(app);
        set_input_enabled(app, true);
        process_requests(app);
    }
}

static void on_param_changed(void *data, uint32_t id, const struct spa_pod *param)
{
    struct app *app = data;
    if (id != SPA_PARAM_Format || param == NULL)
        return;
    struct spa_video_info info;
    if (spa_format_parse(param, &info.media_type, &info.media_subtype) < 0)
        fail("the stream format cannot be parsed");
    if (info.media_type != SPA_MEDIA_TYPE_video || info.media_subtype != SPA_MEDIA_SUBTYPE_raw)
        fail("the stream is not raw video");
    if (spa_format_video_raw_parse(param, &app->format) < 0)
        fail("the raw video format cannot be parsed");
    uint32_t pixel = bytes_per_pixel(app->format.format);
    if (pixel == 0)
        fail("the stream uses unsupported SPA video format %u", app->format.format);
    app->stride = SPA_ROUND_UP_N(app->format.size.width * pixel, 4);
    app->has_format = true;

    uint8_t storage[1024];
    struct spa_pod_builder builder = SPA_POD_BUILDER_INIT(storage, sizeof storage);
    const struct spa_pod *params[3];
    params[0] = spa_pod_builder_add_object(
        &builder, SPA_TYPE_OBJECT_ParamBuffers, SPA_PARAM_Buffers,
        SPA_PARAM_BUFFERS_buffers, SPA_POD_CHOICE_RANGE_Int(8, 4, 32),
        SPA_PARAM_BUFFERS_blocks, SPA_POD_Int(1),
        SPA_PARAM_BUFFERS_dataType, SPA_POD_CHOICE_FLAGS_Int((1 << SPA_DATA_MemPtr) | (1 << SPA_DATA_MemFd)));
    params[1] = spa_pod_builder_add_object(
        &builder, SPA_TYPE_OBJECT_ParamMeta, SPA_PARAM_Meta,
        SPA_PARAM_META_type, SPA_POD_Id(SPA_META_Header),
        SPA_PARAM_META_size, SPA_POD_Int(sizeof(struct spa_meta_header)));
    params[2] = spa_pod_builder_add_object(
        &builder, SPA_TYPE_OBJECT_ParamMeta, SPA_PARAM_Meta,
        SPA_PARAM_META_type, SPA_POD_Id(SPA_META_Cursor),
        SPA_PARAM_META_size,
        SPA_POD_CHOICE_RANGE_Int(
            (int)CURSOR_META_SIZE(CURSOR_BITMAP_DEFAULT, CURSOR_BITMAP_DEFAULT), (int)CURSOR_META_SIZE(1, 1),
            (int)CURSOR_META_SIZE(CURSOR_BITMAP_MAX, CURSOR_BITMAP_MAX)));
    if (pw_stream_update_params(app->stream, params, 3) < 0)
        fail("the stream rejected the buffer and metadata request");
}

static void on_state_changed(void *data, enum pw_stream_state old, enum pw_stream_state state, const char *error)
{
    (void)data;
    (void)old;
    if (state == PW_STREAM_STATE_ERROR)
        fail("the stream failed: %s", error != NULL ? error : "unknown error");
    if (state == PW_STREAM_STATE_UNCONNECTED)
        fail("the stream ended");
}

static void on_core_error(void *data, uint32_t id, int seq, int res, const char *message)
{
    (void)data;
    (void)seq;
    fail("PipeWire error on object %u: %s (%s)", id, message, spa_strerror(res));
}

static void on_signal(void *data, int number)
{
    struct app *app = data;
    (void)number;
    app->exit_code = 0;
    pw_main_loop_quit(app->loop);
}

static const struct pw_stream_events stream_events = {
    PW_VERSION_STREAM_EVENTS,
    .state_changed = on_state_changed,
    .param_changed = on_param_changed,
    .remove_buffer = on_remove_buffer,
    .process = on_process,
};

static const struct pw_core_events core_events = {
    PW_VERSION_CORE_EVENTS,
    .error = on_core_error,
};

static long parse_number(const char *text, const char *name, long minimum, long maximum)
{
    char *end = NULL;
    errno = 0;
    long value = strtol(text, &end, 10);
    if (text[0] == '\0' || *end != '\0' || errno != 0 || value < minimum || value > maximum)
        fail("%s must be an integer from %ld to %ld, got \"%s\"", name, minimum, maximum, text);
    return value;
}

static int usage(void)
{
    fprintf(stderr, "usage: " PROGRAM " <pipewire-fd> <node-id>\n");
    return 2;
}

static const struct spa_pod *format_request(struct spa_pod_builder *builder)
{
    struct spa_rectangle size = SPA_RECTANGLE(1920, 1080);
    struct spa_rectangle smallest = SPA_RECTANGLE(1, 1);
    struct spa_rectangle largest = SPA_RECTANGLE(16384, 16384);
    struct spa_fraction rate = SPA_FRACTION(30, 1);
    struct spa_fraction slowest = SPA_FRACTION(0, 1);
    struct spa_fraction fastest = SPA_FRACTION(1000, 1);
    return spa_pod_builder_add_object(
        builder, SPA_TYPE_OBJECT_Format, SPA_PARAM_EnumFormat,
        SPA_FORMAT_mediaType, SPA_POD_Id(SPA_MEDIA_TYPE_video),
        SPA_FORMAT_mediaSubtype, SPA_POD_Id(SPA_MEDIA_SUBTYPE_raw),
        SPA_FORMAT_VIDEO_format,
        SPA_POD_CHOICE_ENUM_Id(
            7, SPA_VIDEO_FORMAT_BGRx, SPA_VIDEO_FORMAT_BGRx, SPA_VIDEO_FORMAT_BGRA, SPA_VIDEO_FORMAT_RGBx,
            SPA_VIDEO_FORMAT_RGBA, SPA_VIDEO_FORMAT_RGB, SPA_VIDEO_FORMAT_BGR),
        SPA_FORMAT_VIDEO_size, SPA_POD_CHOICE_RANGE_Rectangle(&size, &smallest, &largest),
        SPA_FORMAT_VIDEO_framerate, SPA_POD_CHOICE_RANGE_Fraction(&rate, &slowest, &fastest));
}

int main(int argc, char **argv)
{
    if (argc != 3)
        return usage();
    long descriptor = parse_number(argv[1], "the PipeWire descriptor", FIRST_FREE_DESCRIPTOR, INT_MAX);
    long node = parse_number(argv[2], "the node id", 0, (long)UINT32_MAX - 1);
    if (fcntl((int)descriptor, F_GETFD) < 0)
        fail("descriptor %ld is not open: %s", descriptor, strerror(errno));

    signal(SIGPIPE, SIG_IGN);
    pw_init(NULL, NULL);

    struct app app = {.exit_code = 1};
    app.loop = pw_main_loop_new(NULL);
    if (app.loop == NULL)
        fail("cannot create the main loop");
    struct pw_loop *loop = pw_main_loop_get_loop(app.loop);
    pw_loop_add_signal(loop, SIGINT, on_signal, &app);
    pw_loop_add_signal(loop, SIGTERM, on_signal, &app);

    app.context = pw_context_new(loop, NULL, 0);
    if (app.context == NULL)
        fail("cannot create the PipeWire context: %s", strerror(errno));
    app.core = pw_context_connect_fd(app.context, (int)descriptor, NULL, 0);
    if (app.core == NULL)
        fail("cannot connect to PipeWire on descriptor %ld: %s", descriptor, strerror(errno));
    pw_core_add_listener(app.core, &app.core_listener, &core_events, &app);

    struct pw_properties *properties = pw_properties_new(
        PW_KEY_MEDIA_TYPE, "Video", PW_KEY_MEDIA_CATEGORY, "Capture", PW_KEY_MEDIA_ROLE, "Screen", NULL);
    app.stream = pw_stream_new(app.core, PROGRAM, properties);
    if (app.stream == NULL)
        fail("cannot create the stream: %s", strerror(errno));
    pw_stream_add_listener(app.stream, &app.stream_listener, &stream_events, &app);

    uint8_t storage[1024];
    struct spa_pod_builder builder = SPA_POD_BUILDER_INIT(storage, sizeof storage);
    const struct spa_pod *params[1] = {format_request(&builder)};
    int connected = pw_stream_connect(
        app.stream, PW_DIRECTION_INPUT, (uint32_t)node, PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS,
        params, 1);
    if (connected < 0)
        fail("cannot open the stream on node %ld: %s", node, spa_strerror(connected));

    app.stdin_source = pw_loop_add_io(loop, STDIN_FILENO, SPA_IO_IN, false, on_stdin, &app);
    if (app.stdin_source == NULL)
        fail("cannot watch the request pipe");

    pw_main_loop_run(app.loop);

    pw_stream_destroy(app.stream);
    pw_core_disconnect(app.core);
    pw_context_destroy(app.context);
    pw_main_loop_destroy(app.loop);
    pw_deinit();
    free(app.held.copy);
    return app.exit_code;
}
