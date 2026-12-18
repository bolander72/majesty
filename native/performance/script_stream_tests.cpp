// Exercise the actual guest memory accessors and scheduler without game files.
// Only the open handle and translated guest calls are test doubles.
#include "runtime/memory.h"
#include "runtime/win32.h"
#include <cassert>
#include <cstdio>

namespace {
constexpr uint32_t stack = 0x04001000, stream = 0x02000000, vb = stream + 0x100;
constexpr uint32_t ios = stream + 32, buf = stream + 0x200, data = stream + 0x400;
constexpr uint32_t descriptors = stream + 0x1000, dest = stream + 0x2000;
constexpr uint32_t catalog = stream + 0x3000, head = catalog + 0x200, root = head + 0x100;
constexpr uint32_t table = root + 16, entries = table + 0x400;
const std::string game = "/opfs/test/game";
std::string filename = game + "/DataMX/bytecode.bcd";
int64_t fileOffset = 1024;
unsigned fallbacks, pumps, selections, checks;

bool filePosition(uint32_t handle, std::string *path, int64_t *position) {
    if (handle != 7)
        return false;
    *path = filename;
    *position = fileOffset;
    return true;
}

X86 call(uint32_t ret, uint32_t self = stream, uint32_t arg = 0, uint32_t len = 0) {
    X86 c{};
    c.r[R_ESP] = stack;
    c.r[R_ECX] = self;
    wr32(stack, ret);
    wr32(stack + 4, arg);
    wr32(stack + 8, len);
    return c;
}

void check(bool ok) {
    ++checks;
    assert(ok);
}
} // namespace

#define win32_file_handle_position filePosition
#include "script_stream.cpp"
#undef win32_file_handle_position

uint8_t recomp_hooked[1]{};
extern "C" int32_t recomp_index_of(uint32_t pc) {
    return pc == 0x00614f80 ? 0 : -1;
}
extern "C" int recomp_is_call_return(uint32_t) {
    return 1;
}
extern "C" void recomp_jump(X86 *, uint32_t) {
    assert(false);
}
extern "C" void recomp_call(X86 *c, uint32_t pc) {
    check(pc == 0x00602320 && c->r[R_ECX] == table);
    check(rd32(c->r[R_ESP]) == 0x00614fbd);
    ++selections;
    finish(c, entries + 28, 0, 4);
}
extern "C" void fn_0064b366(X86 *) {
    ++fallbacks;
}
extern "C" void fn_0064b2fa(X86 *) {
    ++fallbacks;
}
extern "C" void fn_0064b45f(X86 *) {
    ++fallbacks;
}
extern "C" void fn_00656b16(X86 *) {
    ++fallbacks;
}
extern "C" void fn_0060ec30(X86 *) {
    ++fallbacks;
}
extern "C" void fn_00601880(X86 *) {
    ++fallbacks;
}
extern "C" void fn_00614f80(X86 *) {
    ++fallbacks;
}
extern "C" void majesty_browser_loading_poll(X86 *c) {
    ++pumps;
    finish(c, 1, 0, 4);
}

namespace {
void expectFallback(X86 c, void (*adapter)(X86 *)) {
    unsigned before = fallbacks;
    X86 saved = c;
    adapter(&c);
    check(fallbacks == before + 1 && c.r[R_ESP] == saved.r[R_ESP] && c.eip == saved.eip);
}

void streamTests() {
    wr32(stream, vb);
    wr32(vb + 4, ios - stream);
    wr32(ios + 4, buf);
    wr32(buf, 0x0068c80c);
    wr32(buf + 0x10, data);
    wr32(buf + 0x14, data + 512);
    wr32(buf + 0x24, data);
    wr32(buf + 0x28, data + 32);
    wr32(buf + 0x2c, data + 512);
    wr32(buf + 0x4c, 0);
    wr32(0x00723ba0, 32);
    wr32(0x00723aa0, descriptors);
    wr32(descriptors, 7);
    wr8(descriptors + 4, 1);
    wr32(descriptors + 8, 1);
    for (unsigned i = 0; i < 512; ++i)
        wr8(data + i, uint8_t(i));

    X86 c = call(0x004e68ea);
    majesty_stream_position(&c);
    check(c.r[R_EAX] == 544 && c.r[R_ESP] == stack + 4 && c.eip == 0x004e68ea);
    for (unsigned i = 1; i <= 32; ++i) {
        wr32(buf + 0x28, data + 32);
        c = call(0x004ef714, stream, dest, i);
        majesty_stream_read(&c);
        check(c.r[R_EAX] == stream && c.r[R_ESP] == stack + 12 && c.eip == 0x004ef714);
        check(rd32(stream + 8) == i && rd32(buf + 0x28) == data + 32 + i);
        check(std::memcmp(gm_ptr(data + 32), gm_ptr(dest), i) == 0);
        if (i < 32) {
            c = call(0x004e6a78, stream, 0u - i, 1);
            majesty_stream_rewind(&c);
            check(rd32(buf + 0x28) == data + 32 && c.r[R_ESP] == stack + 12 &&
                  c.r[R_EAX] == stream);
        }
    }
    wr32(buf + 0x28, data + 510);
    wr32(dest, 0xdeadbeef);
    expectFallback(call(0x004ef8a5, stream, dest, 4), majesty_stream_read);
    expectFallback(call(0x004ef714, stream, data, 1), majesty_stream_read);
    expectFallback(call(0x004ef714, stream, GUEST_SIZE - 1, 2), majesty_stream_read);
    expectFallback(call(0x004ef714, stream, dest, 0), majesty_stream_read);
    expectFallback(call(0x004ef714, stream, dest, 33), majesty_stream_read);
    expectFallback(call(0x004e6a78, stream, -32u, 1), majesty_stream_rewind);
    expectFallback(call(0x004e6a78, stream, -1u, 0), majesty_stream_rewind);
    expectFallback(call(0x004e6a78, stream, 1, 1), majesty_stream_rewind);
    check(rd32(dest) == 0xdeadbeef && rd32(stream + 8) == 32 && rd32(buf + 0x28) == data + 510);
    wr32(buf + 0x28, data + 1);
    expectFallback(call(0x004e6a78, stream, -2u, 1), majesty_stream_rewind);
    expectFallback(call(0x004e68e9), majesty_stream_position);
    expectFallback(call(0x004e68ea, GUEST_SIZE - 1), majesty_stream_position);
    fileOffset = 9;
    expectFallback(call(0x004e68ea), majesty_stream_position);
    fileOffset = 1024;
    for (auto field : {ios + 8, ios + 0x20, ios + 0x44, buf + 0x40, buf + 0x18, descriptors + 24}) {
        wr32(field, 1);
        expectFallback(call(0x004e68ea), majesty_stream_position);
        wr32(field, 0);
    }
    for (auto flags : {0, 3, 0x81, 0x41, 9}) {
        wr8(descriptors + 4, uint8_t(flags));
        expectFallback(call(0x004ef9a5, stream, dest, 1), majesty_stream_read);
    }
    wr8(descriptors + 4, 1);
    wr32(descriptors, 8);
    expectFallback(call(0x004e68ea), majesty_stream_position);
    wr32(descriptors, 7);
    for (auto path : {game + "/save.sav", game + "2/x.bcd", game + "/file.bcd.tmp"}) {
        filename = path;
        expectFallback(call(0x004ef9a5, stream, dest, 1), majesty_stream_read);
    }
    check(rd32(buf + 0x28) == data + 1 && rd32(stream + 8) == 32);
}

void startupTests() {
    X86 c = call(0x004d9824);
    c.r[R_EDI] = 15;
    majesty_startup_pump(&c);
    check(pumps == 1 && c.r[R_EDI] == 15u - 3000u && c.r[R_ESP] == stack + 4);
    c = call(0x004d9825);
    c.r[R_EDI] = 15;
    majesty_startup_pump(&c);
    check(pumps == 2 && c.r[R_EDI] == 15);
    wr32(stack + 12, data);
    wr32(stack + 16, 1);
    wr32(stack + 20, dest);
    wr32(stack + 24, 3);
    wr32(stack + 28, 0);
    wr32(stack + 32, 1);
    wr8(data, 'A');
    expectFallback(call(0x0064dfc6, stream, 0, 0x100), majesty_lowercase);
    wr32(0x0072364c, 1);
    for (unsigned ch = 0; ch < 256; ch++) {
        c = call(0x0064dfc6, stream, 0, 0x100);
        wr8(data, uint8_t(ch));
        wr32(dest, 0xcccccccc);
        if (ch >= 'A' && ch <= 'Z') {
            majesty_lowercase(&c);
            check(rd32(dest) == 0xcccccc00 + ch + 32 && c.r[R_EAX] == 1 && c.r[R_ESP] == stack + 4);
        } else {
            expectFallback(c, majesty_lowercase);
            check(rd32(dest) == 0xcccccccc);
        }
    }
    wr8(data, 'A');
    expectFallback(call(0x0064dfc6, stream, 0, 0x200), majesty_lowercase);
    wr32(stack + 16, 2);
    expectFallback(call(0x0064dfc6, stream, 0, 0x100), majesty_lowercase);
}

void tileTests() {
    const uint32_t nil = head + 0x800, left = root + 0x80, right = root + 0x100;
    wr32(catalog + 0x58, 0x0068bd2c);
    wr32(catalog + 0x60, head);
    wr32(0x0071fd0c, nil);
    wr32(head + 4, root);
    for (auto node : {root, left, right}) {
        wr32(node, nil);
        wr32(node + 8, nil);
        wr32(node + 16, 0x0068bc64);
    }
    wr32(root, left);
    wr32(root + 8, right);
    wr32(root + 12, 10);
    wr32(left + 12, 3);
    wr32(right + 12, 0xffffffff);
    for (auto node : {root, left, right}) {
        X86 c = call(0x00614e8b, catalog, rd32(node + 12));
        majesty_tile_lookup(&c);
        check(c.r[R_EAX] == node + 16 && c.r[R_ESP] == stack + 8);
    }
    expectFallback(call(0x00614e8b, catalog, 11), majesty_tile_lookup);
    wr32(left, left);
    expectFallback(call(0x00614e8b, catalog, 1), majesty_tile_lookup);
    wr8(catalog + 0x64, 1);
    expectFallback(call(0x00614e8b, catalog, 10), majesty_tile_lookup);

    wr32(table + 0x2c, entries);
    wr32(table + 0x34, entries + 56);
    for (auto size : {0u, 55u, 84u}) {
        wr32(table + 0x30, entries + size);
        expectFallback(call(0x00614ea7, stack + 8, table), majesty_tile_copy);
    }
    wr32(table + 0x30, entries + 56);
    wr32(entries + 28 + 4, 0xabcd);
    recomp_hooked[0] = 1;
    expectFallback(call(0x00614ea7, stack + 8, table), majesty_tile_copy);
    recomp_hooked[0] = 0;
    expectFallback(call(0x00614ea7, stack + 12, table), majesty_tile_copy);
    expectFallback(call(0x00614eae, stream, 0x0068bc64), majesty_tile_select);
    X86 c = call(0x00614ea7, stack + 8, table);
    majesty_tile_copy(&c);
    check(c.r[R_ESP] == stack + 8 && c.eip == 0x00614ea7);
    c.r[R_ECX] = catalog;
    c.r[R_ESP] -= 4;
    wr32(c.r[R_ESP], 0x00614eae);
    majesty_tile_select(&c);
    check(selections == 1 && c.r[R_EAX] == 0xabcd && c.eip == 0x00614eae &&
          c.r[R_ESP] == stack + 72);
    check(rd32(table + 0x2c) == entries && rd32(entries + 32) == 0xabcd);
}
} // namespace

int main() {
    mem_init();
    win32_init(game);
    sched_set_guest_thread(true);
    streamTests();
    startupTests();
    tileTests();
    sched_set_guest_thread(false);
    mem_shutdown();
    std::printf("%u checks, %u fallbacks\n", checks, fallbacks);
}
