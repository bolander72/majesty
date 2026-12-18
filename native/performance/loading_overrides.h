// Direct-call overrides for the pinned Gold HD browser build.
#pragma once
void majesty_stream_position(X86 *c);
void majesty_stream_rewind(X86 *c);
void majesty_stream_read(X86 *c);
void majesty_startup_pump(X86 *c);
void majesty_lowercase(X86 *c);
void majesty_tile_lookup(X86 *c);
void majesty_tile_copy(X86 *c);
void majesty_tile_select(X86 *c);

#define FN_0064b366 majesty_stream_position
#define FN_0064b2fa majesty_stream_rewind
#define FN_0064b45f majesty_stream_read
// Keep the network adapter in the chain, including its multiplayer wait.
#undef FN_004f6080
#define FN_004f6080 majesty_startup_pump
#define FN_00656b16 majesty_lowercase
#define FN_0060ec30 majesty_tile_lookup
#define FN_00601880 majesty_tile_copy
#define FN_00614f80 majesty_tile_select
