// MSVC binary stream adapter for the pinned Gold HD player. These wrappers
// only handle operations already satisfied by the original filebuf. Underflow,
// writes, failures, and arbitrary seeks still execute the translated CRT.
#include "runtime/guest.h"
#include "runtime/win32.h"
#include "platform/os.h"
#include <cstring>
#include <string>

extern "C" void fn_0064b366(X86 *);
extern "C" void fn_0064b2fa(X86 *);
extern "C" void fn_0064b45f(X86 *);
void sched_checkpoint();

namespace {
bool valid(uint32_t p, uint32_t n) {
    return p >= GUEST_NULL_LIMIT && gm_valid(p, n);
}

bool enabled() {
    static const bool use = !recomp_env("LEGACY_SCRIPT_STREAM");
    return use && !g_watch_len && !g_dirty_count && sched_is_guest_thread();
}

struct Window {
    uint32_t ios, buf, begin, current, end, handle;

    // 0064b826 locks the stream and its associated filebuf. The scheduler
    // baton excludes other guest code until the next checkpoint. Bail out
    // if either lock has an owner or the stream needs a tied output flush.
    bool inspect(uint32_t stream) {
        if (!valid(stream, 12))
            return false;
        uint32_t vb = rd32(stream);
        if (!valid(vb, 8))
            return false;
        uint32_t offset = rd32(vb + 4);
        if (offset > 512 || !valid(stream, offset + 0x50))
            return false;
        ios = stream + offset;
        if (rd32(ios + 8) || rd32(ios + 0x20) || rd32(ios + 0x38 + 12))
            return false;
        buf = rd32(ios + 4);
        // 00649116 installs this filebuf vtable. 006492f0 refills the get
        // area and 006493d4 rewinds unread bytes when the file is synced.
        if (!valid(buf, 0x54) || rd32(buf) != 0x0068c80c || rd32(buf + 8) ||
            rd32(buf + 0x34 + 12) || rd32(buf + 0x18) || rd32(buf + 0x1c) || rd32(buf + 0x20))
            return false;
        begin = rd32(buf + 0x10);
        current = rd32(buf + 0x28);
        end = rd32(buf + 0x2c);
        if (!valid(begin, 512) || rd32(buf + 0x14) != begin + 512 || rd32(buf + 0x24) != begin ||
            current < begin || current > end || end > begin + 512)
            return false;

        // 006575fc resolves the CRT descriptor. Exclude text conversion,
        // pending EOF, devices, pipes, and a busy descriptor lock.
        uint32_t fd = rd32(buf + 0x4c);
        if (fd >= 2048 || fd >= rd32(0x00723ba0))
            return false;
        uint32_t group = rd32(0x00723aa0 + 4 * (fd / 32));
        if (!valid(group, 32 * 36))
            return false;
        uint32_t entry = group + (fd % 32) * 36;
        if ((rd8(entry + 4) & 0xcb) != 1 || !rd32(entry + 8) || rd32(entry + 12 + 12))
            return false;
        handle = rd32(entry);
        return true;
    }

    bool script(int64_t &position) const {
        // Reuse path storage. Recheck the live handle on every operation so
        // closing a file or reusing a descriptor cannot reuse an old result.
        static thread_local std::string path;
        if (!win32_file_handle_position(handle, &path, &position))
            return false;
        const auto &root = win32_game_dir();
        return path.size() > root.size() + 5 && path.compare(0, root.size(), root) == 0 &&
               path[root.size()] == '/' && path.compare(path.size() - 4, 4, ".bcd") == 0;
    }
};

void finish(X86 *c, uint32_t result, uint32_t ecx, uint32_t pop) {
    c->r[R_EAX] = result;
    c->r[R_ECX] = ecx;
    c->eip = rd32(c->r[R_ESP]);
    c->r[R_ESP] += pop;
    recomp_return(c);
}
} // namespace

// The original string reader 004e68d0 starts by calling tellg, which flushes
// the read buffer just to ask for the current position. In a binary stream
// the logical cursor is the descriptor position minus the unread suffix.
extern "C" void majesty_stream_position(X86 *c) {
    if (rd32(c->r[R_ESP]) == 0x004e68ea && enabled()) {
        sched_checkpoint();
        Window w;
        int64_t pos;
        if (w.inspect(c->r[R_ECX]) && w.script(pos) && pos >= w.end - w.begin && pos <= INT32_MAX) {
            finish(c, uint32_t(pos) - (w.end - w.current), w.buf + 0x34, 4);
            return;
        }
    }
    fn_0064b366(c);
}

// After finding a terminator in its 32-byte block the same reader seeks back
// by the unused suffix. Leave the descriptor at the end of the get area.
extern "C" void majesty_stream_rewind(X86 *c) {
    const uint32_t sp = c->r[R_ESP];
    if (rd32(sp) == 0x004e6a78 && rd32(sp + 8) == 1 && enabled()) {
        sched_checkpoint();
        Window w;
        int64_t pos;
        uint32_t back = 0u - rd32(sp + 4);
        if (back && back < 32 && w.inspect(c->r[R_ECX]) && back <= w.current - w.begin &&
            w.script(pos)) {
            wr32(w.buf + 0x28, w.current - back);
            finish(c, c->r[R_ECX], w.buf + 0x34, 12);
            return;
        }
    }
    fn_0064b2fa(c);
}

// Only the game's string, DWORD and byte input adapters. Each immediately
// reloads its scratch registers. Consume a complete small read or fall back
// before changing any state, including the stream's gcount field.
extern "C" void majesty_stream_read(X86 *c) {
    const uint32_t sp = c->r[R_ESP], pc = rd32(sp);
    if ((pc == 0x004ef714 || pc == 0x004ef8a5 || pc == 0x004ef9a5) && enabled()) {
        sched_checkpoint();
        Window w;
        int64_t pos;
        uint32_t to = rd32(sp + 4), n = rd32(sp + 8), stream = c->r[R_ECX];
        if (n && n <= 32 && valid(to, n) && w.inspect(stream) && n <= w.end - w.current &&
            (to + n <= w.begin || to >= w.begin + 512) && w.script(pos)) {
            std::memcpy(gm_ptr(to), gm_ptr(w.current), n);
            wr32(w.buf + 0x28, w.current + n);
            wr32(stream + 8, n);
            finish(c, stream, w.ios + 0x38, 12);
            return;
        }
    }
    fn_0064b45f(c);
}

// The original startup sequence times initialization and pumps messages
// until at least 3000 ms have elapsed (004d9814..004d982d). Keep one pump
// after initialization, but retire that local minimum. EDI is overwritten
// before its next use outside the loop. No game or system clock is changed.
extern "C" void majesty_browser_loading_poll(X86 *);
extern "C" void majesty_startup_pump(X86 *c) {
    bool startup = rd32(c->r[R_ESP]) == 0x004d9824 && enabled();
    majesty_browser_loading_poll(c);
    if (startup && c->eip == 0x004d9824)
        c->r[R_EDI] -= 3000u;
}

// MSVC tolower sends a single uppercase byte through a pair of wide
// conversions and LCMapStringW. Match the runtime's ASCII mapping only
// after the CRT has selected its wide implementation. Keep the original
// probe and all other locale, multibyte and output-size handling.
extern "C" void fn_00656b16(X86 *);
extern "C" void majesty_lowercase(X86 *c) {
    const uint32_t sp = c->r[R_ESP];
    if (rd32(sp) == 0x0064dfc6 && enabled()) {
        sched_checkpoint();
        uint32_t src = rd32(sp + 12), dst = rd32(sp + 20);
        if (rd32(0x0072364c) == 1 && rd32(sp + 4) == rd32(0x00723518) && rd32(sp + 8) == 0x100 &&
            rd32(sp + 16) == 1 && rd32(sp + 24) == 3 && !rd32(sp + 28) && rd32(sp + 32) == 1 &&
            valid(src, 1) && valid(dst, 3)) {
            uint8_t ch = rd8(src);
            if (ch >= 'A' && ch <= 'Z') {
                wr8(dst, ch + ('a' - 'A'));
                finish(c, 1, c->r[R_ECX], 4);
                return;
            }
        }
    }
    fn_00656b16(c);
}

// 00614dd0 looks up a weighted terrain table for every tile. Its map
// operator[] constructs two default tables (including strings) even on a
// hit. Follow the unsigned unique-key tree in 0060a190 for hits only.
extern "C" void fn_0060ec30(X86 *);
extern "C" void majesty_tile_lookup(X86 *c) {
    const uint32_t sp = c->r[R_ESP];
    if (rd32(sp) == 0x00614e8b && enabled()) {
        sched_checkpoint();
        uint32_t catalog = c->r[R_ECX], key = rd32(sp + 4);
        if (valid(catalog, 0x6c) && rd32(catalog + 0x58) == 0x0068bd2c && !rd8(catalog + 0x64)) {
            uint32_t head = rd32(catalog + 0x60), nil = rd32(0x0071fd0c);
            if (valid(head, 12) && nil) {
                uint32_t node = rd32(head + 4);
                for (unsigned depth = 0;
                     depth < 64 && node != nil && node != head && valid(node, 0x4c); ++depth) {
                    uint32_t found = rd32(node + 12);
                    if (key == found) {
                        if (rd32(node + 16) == 0x0068bc64) {
                            finish(c, node + 16, catalog + 0x5c, 8);
                            return;
                        }
                        break;
                    }
                    node = rd32(node + (key < found ? 0 : 8));
                }
            }
        }
    }
    fn_0060ec30(c);
}

namespace {
bool hooked(uint32_t address) {
    int32_t index = recomp_index_of(address);
    return index >= 0 && __atomic_load_n(&recomp_hooked[index], __ATOMIC_ACQUIRE);
}
} // namespace

// The call pair at 00614ea2 and 00614ea9 makes two deep copies, calls
// 00602320 once and reads the result's ID. That selector only reads the
// vector bounds and each entry's weight. Borrow the immutable table for
// this call in the outgoing argument slot. No cache survives a tile.
// No checkpoint or guest instruction other than MOV ECX,ESI and CALL
// separates this return from the consumer below.
extern "C" void fn_00601880(X86 *);
extern "C" void majesty_tile_copy(X86 *c) {
    const uint32_t sp = c->r[R_ESP], dst = c->r[R_ECX];
    if (rd32(sp) == 0x00614ea7 && dst == sp + 8 && enabled() && !recomp_resumable_stacks) {
        sched_checkpoint();
        uint32_t src = rd32(sp + 4);
        if (valid(src, 0x38) && valid(dst, 0x38) && rd32(src) == 0x0068bc64 &&
            !hooked(0x00614f80) && !hooked(0x00602320) && !hooked(0x00601960)) {
            uint32_t first = rd32(src + 0x2c), end = rd32(src + 0x30);
            if (end > first && (end - first) % 28 == 0 && end <= rd32(src + 0x34) &&
                valid(first, end - first)) {
                // A constructed argument always starts with vtable 0068bc64.
                wr32(dst, 0);
                wr32(dst + 4, src);
                finish(c, dst, dst, 8);
                return;
            }
        }
    }
    fn_00601880(c);
}

extern "C" void fn_00614f80(X86 *);
extern "C" void majesty_tile_select(X86 *c) {
    const uint32_t sp = c->r[R_ESP];
    if (rd32(sp) != 0x00614eae || rd32(sp + 4) != 0) {
        fn_00614f80(c);
        return;
    }
    // Preserve the translated selector and its RNG, including the original
    // zero-weight and boundary behavior. The return ID is read by 0060d6f0.
    c->r[R_ECX] = rd32(sp + 8);
    c->r[R_ESP] = sp - 4;
    wr32(sp - 4, 0x00614fbd);
    recomp_call(c, 0x00602320);
    if (c->eip == 0x00614fbd && c->r[R_ESP] == sp)
        finish(c, rd32(c->r[R_EAX] + 4), c->r[R_ECX], 0x44);
}
