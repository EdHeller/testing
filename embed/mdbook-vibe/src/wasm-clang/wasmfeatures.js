// WebAssembly 3.0 features the compiler can use for programs, and a check of which ones
// this browser (or Node) accepts. WebAssembly 3.0 (2025) standardised, among others: tail calls,
// extended constant expressions, relaxed SIMD, exception handling with exnref, multiple memories,
// 64-bit memories, and garbage collection. C and C++ programs here can use the first
// three directly (plus exnref when C++ exceptions are on); the rest need things a plain
// C/C++ program doesn't have (a wasm64 C library, GC types) and aren't used.
//
// Each probe is a tiny module that only validates when the feature is understood.
(function (root) {
  const header = [0, 0x61, 0x73, 0x6d, 1, 0, 0, 0];
  const section = (id, bytes) => [id, bytes.length, ...bytes];
  // A module with one function type () -> () and one function with this body.
  const withBody = body => new Uint8Array([
    ...header,
    ...section(1, [1, 0x60, 0, 0]),
    ...section(3, [1, 0]),
    ...section(10, [1, body.length, ...body]),
  ]);
  const v128zero = [0xfd, 0x0c, ...new Array(16).fill(0)];
  const PROBES = {
    // return_call 0
    'tail-call': withBody([0, 0x12, 0x00, 0x0b]),
    // a global initialised with i32.const 1; i32.const 2; i32.add
    'extended-const': new Uint8Array([...header, ...section(6, [1, 0x7f, 0, 0x41, 1, 0x41, 2, 0x6a, 0x0b])]),
    // v128.const; drop
    'simd128': withBody([0, ...v128zero, 0x1a, 0x0b]),
    // i32x4.relaxed_trunc_f32x4_s on a v128 constant; drop
    'relaxed-simd': withBody([0, ...v128zero, 0xfd, 0x81, 0x02, 0x1a, 0x0b]),
    // try_table with no catches (the exnref encoding of exception handling)
    'exnref': withBody([0, 0x1f, 0x40, 0x00, 0x0b, 0x0b]),
  };
  const supported = name => { try { return WebAssembly.validate(PROBES[name]); } catch (e) { return false; } };
  // The features to pass to the compiler (exnref is separate: it's tied to C++ exceptions).
  const CODEGEN = ['tail-call', 'extended-const', 'simd128', 'relaxed-simd'];
  root.WasmFeatures = {
    probes: PROBES,
    supported,
    // Features from CODEGEN this runtime accepts (relaxed-simd needs simd128).
    codegen() {
      const list = CODEGEN.filter(supported);
      return list.includes('relaxed-simd') && !list.includes('simd128') ? list.filter(f => f !== 'relaxed-simd') : list;
    },
    exnref: () => supported('exnref'),
    // Names in the "target_features" custom section of a .wasm file, which says what the
    // compiler used.
    used(bytes) {
      const u8 = new Uint8Array(bytes);
      let p = 8;
      const leb = () => { let r = 0, s = 0, b; do { b = u8[p++]; r |= (b & 0x7f) << s; s += 7; } while (b & 0x80); return r >>> 0; };
      const str = () => { const n = leb(); const s = new TextDecoder().decode(u8.subarray(p, p + n)); p += n; return s; };
      while (p < u8.length) {
        const id = u8[p++];
        const size = leb();
        const end = p + size;
        if (id === 0) {
          if (str() === 'target_features') {
            const out = [];
            for (let n = leb(); n > 0; --n) { p++; out.push(str()); }
            return out;
          }
        }
        p = end;
      }
      return [];
    },
  };
})(typeof self !== 'undefined' ? self : globalThis);
