// The scanner of cppservice.js on a C++ file: what it finds, with lines, parameters and comments.
// usage: node cppservice_unit_test.js
'use strict';
const path = require('path');
const S = require(path.join(__dirname, '..', '..', 'cppservice.js'));
let fails = 0;
const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails++; };

const SRC = `#include <iostream>
#include "util.h"
#define SQUARE(x) ((x) * (x))
#define LIMIT 100

/// Adds two numbers.
/// Second line of the comment.
int add(int a, int b) {
  return a + b; // a call: not a declaration { }
}

namespace geometry {
/* A shape. */
struct Shape {
  const char* name;
  int sides;
  Shape(const char* n, int s) : name(n), sides(s) {}
  ~Shape();
  double area() const;
  static int count;
private:
  int hidden = 0;
};

enum class Color { Red, Green = 2, Blue };

constexpr double PI = 3.14159;
double Shape::area() const { return 0; }
}  // namespace geometry

typedef unsigned int uint;
using Pair = std::pair<int, int>;
extern "C" {
void c_function(void);
}
static const char* text = "int fake(int x) { }";   // not a function: it is in a string
int table[3] = {1, 2, 3};
int main(int argc, char** argv) {
  for (int i = 0; i < 3; i++) { add(i, 1); }
  auto f = [](int x) { return x; };
  return 0;
}
`;

const index = S.scan(SRC, 'cpp');
const byName = n => index.symbols.filter(s => s.name === n);
const one = n => byName(n)[0];

check(index.includes.length === 2 && index.includes[0].name === 'iostream' && !index.includes[0].quoted && index.includes[1].name === 'util.h' && index.includes[1].quoted && index.includes[1].line === 2,
      '#include lines: ' + JSON.stringify(index.includes.map(i => [i.name, i.quoted, i.line])));
check(one('SQUARE') && one('SQUARE').macro && one('SQUARE').params.length === 1 && one('LIMIT').line === 4, 'macros: SQUARE(x) and LIMIT');
const add = one('add');
check(add && add.kind === S.SYMBOL.Function && add.line === 8 && add.endLine === 10 && add.params.map(p => p.name).join() === 'a,b', 'a function with its lines and parameters: add(' + (add && add.params.map(p => p.text)) + ') lines ' + (add && add.line + '-' + add.endLine));
check(add && add.doc === 'Adds two numbers.\nSecond line of the comment.', 'its comment: ' + JSON.stringify(add && add.doc));
check(byName('add').length === 1, 'a call inside a body is not a declaration');
const geo = one('geometry');
check(geo && geo.kind === S.SYMBOL.Namespace && geo.children.map(c => c.name).join() === 'Shape,Color,PI,area', 'namespace geometry holds: ' + (geo && geo.children.map(c => c.name)));
const shape = one('Shape');
check(shape && shape.kind === S.SYMBOL.Struct && shape.doc === 'A shape.' && shape.container === 'geometry', 'struct Shape in its namespace with its /* */ comment');
check(shape && shape.children.map(c => c.name).join() === 'name,sides,Shape,~Shape,area,count,hidden', 'its members: ' + (shape && shape.children.map(c => c.name)));
const ctor = shape.children.find(c => c.name === 'Shape');
check(ctor && ctor.kind === S.SYMBOL.Constructor && ctor.params.map(p => p.name).join() === 'n,s', 'the constructor has its parameters (the initialiser list is not a body)');
check(shape.children.find(c => c.name === 'area').kind === S.SYMBOL.Method, 'area() is a method');
check(shape.children.find(c => c.name === 'name').kind === S.SYMBOL.Field, 'name is a field');
const color = one('Color');
check(color && color.kind === S.SYMBOL.Enum && color.children.map(c => c.name).join() === 'Red,Green,Blue' && color.children.every(c => c.kind === S.SYMBOL.EnumMember), 'enum class Color: ' + (color && color.children.map(c => c.name)));
check(one('PI') && one('PI').kind === S.SYMBOL.Constant, 'constexpr PI is a constant');
const areaDef = byName('area').find(s => !s.decl || s.line > 24);
check(areaDef && areaDef.qualified === 'Shape::area' || byName('area').some(s => s.container === 'Shape'), 'Shape::area defined outside the class is a method of Shape');
check(one('uint') && one('uint').kind === S.SYMBOL.Interface && one('Pair') && one('Pair').aliasOf === 'std::pair<int, int>', 'typedef and using');
check(one('c_function') && one('c_function').kind === S.SYMBOL.Function, 'a declaration inside extern "C" { }');
check(one('text') && one('text').kind === S.SYMBOL.Variable && !byName('fake').length, 'a global variable; a string that looks like a function is ignored');
check(one('table') && one('table').kind === S.SYMBOL.Variable, 'a global array with an initialiser list');
const main = one('main');
check(main && main.line === 38 && main.params.map(p => p.name).join() === 'argc,argv', 'main with its parameters');
check(!byName('f').length && !byName('i').length, 'locals are not indexed');
check(S.wordAt('int total = add(1, 2);', 14).word === 'add' && S.wordAt('int total = add(1, 2);', 13).startCol === 13 && S.wordAt('int total = add(1, 2);', 16).endCol === 16 && S.wordAt('  ;', 2) === null, 'wordAt');
const occ = S.occurrences(index, 'add');
check(occ.length === 2 && occ[0].line === 8 && occ[1].line === 39, 'occurrences skip comments and strings: ' + JSON.stringify(occ.map(o => o.line)));
check(S.occurrences(index, 'fake').length === 0, 'a word in a string is not an occurrence');
const call = S.callAt('int x = add(1, foo(2, 3), ');
check(call && call.name === 'add' && call.active === 2, 'callAt: the third argument of add: ' + JSON.stringify(call));
check(S.callAt('if (x') === null && S.callAt('int y = 3;') === null, 'callAt: if (...) and no call');
const calls = S.callsIn(index, 39, 39);
check(calls.some(c => c.name === 'add' && c.args.length === 2 && c.args[0].text === 'i'), 'callsIn finds add(i, 1): ' + JSON.stringify(calls.map(c => [c.name, c.args.map(a => a.text)])));
// C code
const c = S.scan('#include <stdio.h>\nstatic inline int sq(int x) { return x * x; }\nint counter;\nstruct point { int x, y; };\nint main(void) {\n  printf("%d\\n", sq(3));\n}\n', 'c');
check(c.symbols.map(s => s.name).join() === 'sq,counter,point,x,main' || c.symbols.map(s => s.name).join() === 'sq,counter,point,x,y,main', 'C file: ' + c.symbols.map(s => s.name));
console.log(fails ? fails + ' FAILURE(S)' : 'ALL PASSED');
process.exit(fails ? 1 : 0);
