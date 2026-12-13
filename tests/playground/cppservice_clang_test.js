// The parsers for what clang prints: completions, overloads, type probes.
// usage: node cppservice_clang_test.js
'use strict';
const path = require('path');
const S = require(path.join(__dirname, '..', '..', 'cppservice.js'));
let fails = 0;
const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails++; };

const comp = S.parseCompletions([
  'COMPLETION: bump : [#int#]bump(<#int by#>)',
  'COMPLETION: value : [#int#]value',
  'COMPLETION: size : [#size_type#]size()[# const#] : Returns the size.',
  'COMPLETION: Counter : Counter::',
  'COMPLETION: push_back : [#void#]push_back(<#const int &x#>)',
].join('\n'));
check(comp.length === 4, 'four items, the injected class name skipped: ' + comp.map(c => c.label));
const bump = comp.find(c => c.label === 'bump');
check(bump.kind === 'function' && bump.resultType === 'int' && bump.snippet === 'bump(${1:by})', 'bump: ' + JSON.stringify(bump));
check(comp.find(c => c.label === 'value').kind === 'variable', 'value is a variable');
const size = comp.find(c => c.label === 'size');
check(size.brief === 'Returns the size.' && size.signature.includes('const'), 'size keeps its comment and const: ' + JSON.stringify(size));

const ov = S.parseOverloads('OVERLOAD: [#int#]add(<#int a#>, int b)\nOVERLOAD: [#int#]add(<#int a#>, int b, int c)\nOVERLOAD: [#int#]add(<#int a#>, int b)\n');
check(ov.length === 2 && ov[0].params.join() === 'int a,int b' && ov[1].params.length === 3 && ov[0].label === 'int add(int a, int b)', 'overloads: ' + JSON.stringify(ov.map(o => o.label)));

const src = 'int main() {\n  std::vector<int> v;\n  auto total = v.size();\n  return 0;\n}\n';
const clean = S.blank(src, 'cpp');
const autos = S.autoDeclarations(clean);
check(autos.length === 1 && autos[0].name === 'total' && src.slice(autos[0].at - 1, autos[0].at) === ';', 'auto declaration found, probe after the ;: ' + JSON.stringify(autos));
const built = S.buildProbes(src, [{id: 'a', at: autos[0].at, expr: 'total'}]);
check(built.probes[0].line === 4 && built.text.split('\n')[3].includes('__typeof__(total)'), 'probe on line 4: ' + JSON.stringify(built.probes));
const log = "x.cc:4:50: error: no member named '__vibe' in 'unsigned long'\nx.cc:9:1: error: other\n";
check(S.parseProbeResults(log, built.probes).get('a') === 'unsigned long', 'type read from the message');
check(S.parseProbeResults("x.cc:4:3: error: member reference base type 'typeof (n)' (aka 'int') is not a structure or union", built.probes).get('a') === 'int', 'aka type preferred');
check(S.cleanType('std::__1::vector<int, std::__1::allocator<int>>') === 'std::vector<int, std::allocator<int>>', 'libc++ inline namespace removed');
const e = S.expressionAt('  c.value = 1;', 4, 9);
check(e.expr === 'c.value', 'expression chain: ' + e.expr);
const c2 = S.blank('int main() {\n  std::vector<int> v = {1, 2, 3};\n  return 0;\n}\n', 'cpp');
check(S.probeSite(c2, c2.indexOf('v =') + 1) === c2.indexOf('};') + 2, 'probe site after a brace initialiser');
const c3 = S.blank('int f(int a) const {\n  return a;\n}\n', 'cpp');
check(S.probeSite(c3, c3.indexOf('a)') + 1) === -1, 'no probe site in a function header');
console.log(fails ? fails + ' FAILURE(S)' : 'ALL PASSED');
process.exit(fails ? 1 : 0);
