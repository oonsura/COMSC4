(function () {
  'use strict';

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function getCsrf() {
    if (typeof window.getCsrfTokenValue === 'function') return window.getCsrfTokenValue();
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (m) return decodeURIComponent(m[1]);
    const inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return inp ? inp.value : '';
  }

  const STARTER_CODE = {
    5: {
      code: '#include <stdio.h>\nint main() {\n    int score = 95;\n    float gpa = 3.85;\n    printf("Hello Debsirin!\\n");\n    printf("Score = %d\\tGPA = %.2f\\n", score, gpa);\n    return 0;\n}',
      stdin: '',
    },
    6: {
      code: '#include <stdio.h>\nint main() {\n    int age = 16;\n    float height = 172.5;\n    char grade = \'A\';\n    printf("Age=%d Height=%.1f Grade=%c\\n", age, height, grade);\n    return 0;\n}',
      stdin: '',
    },
    7: {
      code: '#include <stdio.h>\nint main() {\n    int a = 17, b = 5;\n    int q = a / b;\n    int r = a % b;\n    printf("q = %d, r = %d\\n", q, r);\n    printf("5 + 3 * 2 = %d\\n", 5 + 3 * 2);\n    printf("(5 + 3) * 2 = %d\\n", (5 + 3) * 2);\n    return 0;\n}',
      stdin: '',
    },
    8: {
      code: '#include <stdio.h>\nint main() {\n    int x = 10;\n    x += 5;\n    x *= 2;\n    int a = 5, b = a++;\n    int c = 5, d = ++c;\n    printf("x = %d\\n", x);\n    printf("a=%d b=%d | c=%d d=%d\\n", a, b, c, d);\n    return 0;\n}',
      stdin: '',
    },
    9: {
      code: '#include <stdio.h>\nint main() {\n    int a, b;\n    scanf("%d %d", &a, &b);\n    printf("Sum = %d\\n", a + b);\n    printf("Diff = %d\\n", a - b);\n    return 0;\n}',
      stdin: '12 7',
    },
    10: {
      code: '#include <stdio.h>\nint main() {\n    int score;\n    scanf("%d", &score);\n    if (score >= 50) {\n        printf("PASS\\n");\n    }\n    printf("END\\n");\n    return 0;\n}',
      stdin: '68',
    },
    11: {
      code: '#include <stdio.h>\nint main() {\n    int n;\n    scanf("%d", &n);\n    if (n % 2 == 0) {\n        printf("EVEN (เลขคู่)\\n");\n    } else {\n        printf("ODD (เลขคี่)\\n");\n    }\n    return 0;\n}',
      stdin: '15',
    },
    12: {
      code: '#include <stdio.h>\nint main() {\n    int score;\n    scanf("%d", &score);\n    if (score >= 80) printf("Grade A\\n");\n    else if (score >= 70) printf("Grade B\\n");\n    else if (score >= 60) printf("Grade C\\n");\n    else if (score >= 50) printf("Grade D\\n");\n    else printf("Grade F\\n");\n    return 0;\n}',
      stdin: '74',
    },
    13: {
      code: '#include <stdio.h>\nint main() {\n    int score = 65, cert = 0;\n    if (score >= 50 && score <= 79) {\n        printf("Score in 50..79\\n");\n    }\n    if (score >= 80 || cert == 1) {\n        printf("Special PASS\\n");\n    }\n    if (!(cert == 1)) {\n        printf("No cert\\n");\n    }\n    return 0;\n}',
      stdin: '',
    },
    14: {
      code: '#include <stdio.h>\nint main() {\n    int i = 1, sum = 0;\n    while (i <= 5) {\n        sum += i;\n        printf("i=%d sum=%d\\n", i, sum);\n        i++;\n    }\n    return 0;\n}',
      stdin: '',
    },
    15: {
      code: '#include <stdio.h>\nint main() {\n    int i = 10;\n    do {\n        printf("do-while ran: i=%d\\n", i);\n        i++;\n    } while (i <= 5);\n    printf("Final i=%d\\n", i);\n    return 0;\n}',
      stdin: '',
    },
    16: {
      code: '#include <stdio.h>\nint main() {\n    for (int i = 1; i <= 10; i++) {\n        if (i == 4) continue;\n        if (i == 7) break;\n        printf("%d ", i);\n    }\n    printf("\\n");\n    return 0;\n}',
      stdin: '',
    },
    17: {
      code: '#include <stdio.h>\nint main() {\n    int n = 5;\n    for (int i = 1; i <= 12; i++) {\n        printf("%d x %d = %d\\n", n, i, n * i);\n    }\n    return 0;\n}',
      stdin: '',
    },
    18: {
      code: '#include <stdio.h>\nint main() {\n    for (int i = 1; i <= 5; i++) {\n        for (int j = 1; j <= i; j++) {\n            printf("*");\n        }\n        printf("\\n");\n    }\n    return 0;\n}',
      stdin: '',
    },
  };

  // ---------- Tokenizer ----------
  function tokenize(src) {
    const tokens = [];
    let i = 0;
    const n = src.length;
    while (i < n) {
      const ch = src[i];
      if (ch === ' ' || ch === '\t' || ch === '\r' || ch === '\n') { i++; continue; }
      if (ch === '#') {
        while (i < n && src[i] !== '\n') i++;
        continue;
      }
      if (ch === '/' && src[i + 1] === '/') {
        while (i < n && src[i] !== '\n') i++;
        continue;
      }
      if (ch === '/' && src[i + 1] === '*') {
        i += 2;
        while (i < n && !(src[i] === '*' && src[i + 1] === '/')) i++;
        i += 2;
        continue;
      }
      if (ch === '"' || ch === "'") {
        const quote = ch;
        i++;
        let str = '';
        while (i < n && src[i] !== quote) {
          if (src[i] === '\\' && i + 1 < n) {
            const nx = src[i + 1];
            if (nx === 'n') str += '\n';
            else if (nx === 't') str += '\t';
            else if (nx === '\\') str += '\\';
            else if (nx === '"') str += '"';
            else if (nx === "'") str += "'";
            else str += nx;
            i += 2;
          } else {
            str += src[i++];
          }
        }
        i++;
        tokens.push({ t: quote === '"' ? 'STR' : 'CHAR', v: str });
        continue;
      }
      if (/[0-9]/.test(ch)) {
        let num = '';
        let isFloat = false;
        while (i < n && /[0-9.]/.test(src[i])) {
          if (src[i] === '.') isFloat = true;
          num += src[i++];
        }
        if (i < n && (src[i] === 'f' || src[i] === 'F')) { isFloat = true; i++; }
        tokens.push({ t: 'NUM', v: isFloat ? parseFloat(num) : parseInt(num, 10), isFloat });
        continue;
      }
      if (/[A-Za-z_]/.test(ch)) {
        let id = '';
        while (i < n && /[A-Za-z0-9_]/.test(src[i])) id += src[i++];
        tokens.push({ t: 'ID', v: id });
        continue;
      }
      const two = src.slice(i, i + 2);
      if (['==', '!=', '<=', '>=', '&&', '||', '+=', '-=', '*=', '/=', '%=', '++', '--'].includes(two)) {
        tokens.push({ t: 'OP', v: two });
        i += 2;
        continue;
      }
      if ('+-*/%<>=!&(),;{}'.includes(ch)) {
        tokens.push({ t: 'OP', v: ch });
        i++;
        continue;
      }
      throw new Error(`ไม่รู้จักสัญลักษณ์ "${ch}" ในโค้ด`);
    }
    tokens.push({ t: 'EOF', v: '' });
    return tokens;
  }

  // ---------- Parser ----------
  function parseProgram(tokens) {
    let pos = 0;
    const peek = () => tokens[pos];
    const next = () => tokens[pos++];
    const isOp = (v) => peek().t === 'OP' && peek().v === v;
    const isId = (v) => peek().t === 'ID' && peek().v === v;
    const expectOp = (v) => {
      if (!isOp(v)) throw new Error(`คาดหวังเครื่องหมาย "${v}" แต่พบ "${peek().v || 'จบโค้ด'}"`);
      return next();
    };
    const isType = () => peek().t === 'ID' && ['int', 'float', 'double', 'char', 'void'].includes(peek().v);

    function parsePrimary() {
      const tk = peek();
      if (tk.t === 'NUM') { next(); return { k: 'num', v: tk.v, isFloat: tk.isFloat }; }
      if (tk.t === 'STR') { next(); return { k: 'str', v: tk.v }; }
      if (tk.t === 'CHAR') { next(); return { k: 'char', v: tk.v }; }
      if (isOp('(')) {
        next();
        const e = parseExpr();
        expectOp(')');
        return e;
      }
      if (tk.t === 'ID') {
        next();
        if (isOp('(')) {
          next();
          const args = [];
          if (!isOp(')')) {
            do {
              args.push(parseExpr());
              if (isOp(',')) next(); else break;
            } while (true);
          }
          expectOp(')');
          return { k: 'call', name: tk.v, args };
        }
        return { k: 'var', name: tk.v };
      }
      throw new Error(`รูปแบบนิพจน์ไม่ถูกต้องใกล้ "${tk.v || 'จบโค้ด'}"`);
    }

    function parsePostfix() {
      let node = parsePrimary();
      while (isOp('++') || isOp('--')) {
        const op = next().v;
        node = { k: 'post', op, target: node };
      }
      return node;
    }

    function parseUnary() {
      if (isOp('++') || isOp('--')) {
        const op = next().v;
        return { k: 'pre', op, target: parseUnary() };
      }
      if (isOp('!') || isOp('-') || isOp('+') || isOp('&')) {
        const op = next().v;
        return { k: 'unary', op, expr: parseUnary() };
      }
      return parsePostfix();
    }

    function binOp(sub, ops) {
      return function () {
        let left = sub();
        while (peek().t === 'OP' && ops.includes(peek().v)) {
          const op = next().v;
          left = { k: 'bin', op, left, right: sub() };
        }
        return left;
      };
    }

    const parseMul = binOp(parseUnary, ['*', '/', '%']);
    const parseAdd = binOp(parseMul, ['+', '-']);
    const parseRel = binOp(parseAdd, ['<', '<=', '>', '>=']);
    const parseEq = binOp(parseRel, ['==', '!=']);
    const parseAnd = binOp(parseEq, ['&&']);
    const parseOr = binOp(parseAnd, ['||']);

    function parseAssign() {
      const left = parseOr();
      if (peek().t === 'OP' && ['=', '+=', '-=', '*=', '/=', '%='].includes(peek().v)) {
        const op = next().v;
        return { k: 'assign', op, left, right: parseAssign() };
      }
      return left;
    }

    function parseExpr() { return parseAssign(); }

    function parseDecl(needSemi) {
      const dtype = next().v;
      const decls = [];
      do {
        const idTk = next();
        if (idTk.t !== 'ID') throw new Error('คาดหวังชื่อตัวแปรหลังชนิดข้อมูล');
        let init = null;
        if (isOp('=')) { next(); init = parseExpr(); }
        decls.push({ name: idTk.v, init });
        if (isOp(',')) next(); else break;
      } while (true);
      if (needSemi) expectOp(';');
      return { k: 'decl', dtype, decls };
    }

    function parseStmt() {
      if (isOp(';')) { next(); return { k: 'empty' }; }
      if (isOp('{')) {
        next();
        const body = [];
        while (!isOp('}') && peek().t !== 'EOF') body.push(parseStmt());
        expectOp('}');
        return { k: 'block', body };
      }
      if (isId('if')) {
        next();
        expectOp('(');
        const cond = parseExpr();
        expectOp(')');
        const thenB = parseStmt();
        let elseB = null;
        if (isId('else')) { next(); elseB = parseStmt(); }
        return { k: 'if', cond, thenB, elseB };
      }
      if (isId('while')) {
        next();
        expectOp('(');
        const cond = parseExpr();
        expectOp(')');
        return { k: 'while', cond, body: parseStmt() };
      }
      if (isId('do')) {
        next();
        const body = parseStmt();
        if (!isId('while')) throw new Error('คาดหวัง while หลังบล็อก do { ... }');
        next();
        expectOp('(');
        const cond = parseExpr();
        expectOp(')');
        expectOp(';');
        return { k: 'dowhile', cond, body };
      }
      if (isId('for')) {
        next();
        expectOp('(');
        let init = null;
        if (!isOp(';')) {
          if (isType()) init = parseDecl(false);
          else init = { k: 'expr', expr: parseExpr() };
        }
        expectOp(';');
        let cond = null;
        if (!isOp(';')) cond = parseExpr();
        expectOp(';');
        let upd = null;
        if (!isOp(')')) upd = parseExpr();
        expectOp(')');
        return { k: 'for', init, cond, upd, body: parseStmt() };
      }
      if (isId('break')) { next(); expectOp(';'); return { k: 'break' }; }
      if (isId('continue')) { next(); expectOp(';'); return { k: 'continue' }; }
      if (isId('return')) {
        next();
        let expr = null;
        if (!isOp(';')) expr = parseExpr();
        expectOp(';');
        return { k: 'return', expr };
      }
      if (isType()) return parseDecl(true);
      const expr = parseExpr();
      expectOp(';');
      return { k: 'expr', expr };
    }

    // Unwrap optional `int main(...) { ... }`
    const topStmts = [];
    if (isType() && tokens[pos + 1] && tokens[pos + 1].t === 'ID' && tokens[pos + 1].v === 'main') {
      next(); next();
      expectOp('(');
      while (!isOp(')') && peek().t !== 'EOF') next();
      expectOp(')');
      topStmts.push(parseStmt());
    } else {
      while (peek().t !== 'EOF') topStmts.push(parseStmt());
    }
    return { k: 'block', body: topStmts };
  }

  // ---------- Interpreter ----------
  function runMiniC(src, stdinRaw) {
    const tokens = tokenize(src);
    const ast = parseProgram(tokens);
    const vars = {};
    const output = [];
    const stdinTokens = String(stdinRaw || '').trim().split(/\s+/).filter(Boolean);
    let stdinIdx = 0;
    let steps = 0;
    const MAX_STEPS = 2500;
    const BREAK = Symbol('break');
    const CONT = Symbol('continue');
    const RET = Symbol('return');

    function tick() {
      steps++;
      if (steps > MAX_STEPS) {
        throw new Error('หยุดทำงานอัตโนมัติ: ตรวจพบการวนซ้ำเกินกำหนด (อาจเกิด Infinite Loop)');
      }
    }

    function coerce(dtype, val) {
      if (dtype === 'int') return { type: 'int', value: Math.trunc(Number(val) || 0) };
      if (dtype === 'char') {
        if (typeof val === 'string') return { type: 'char', value: val.length ? val[0] : '\0' };
        return { type: 'char', value: String.fromCharCode(Number(val) || 0) };
      }
      return { type: dtype, value: Number(val) || 0 };
    }

    function formatPrintf(fmt, args) {
      let argIdx = 0;
      return String(fmt).replace(/%%|%(\.(\d+))?([dfcs])/g, (m, _dot, prec, spec) => {
        if (m === '%%') return '%';
        const v = argIdx < args.length ? args[argIdx++] : 0;
        if (spec === 'd') return String(Math.trunc(Number(v) || 0));
        if (spec === 'f') {
          const p = prec !== undefined ? parseInt(prec, 10) : 6;
          return (Number(v) || 0).toFixed(p);
        }
        if (spec === 'c') return typeof v === 'string' ? (v[0] || '') : String.fromCharCode(Number(v) || 0);
        if (spec === 's') return String(v == null ? '' : v);
        return m;
      });
    }

    function evalExpr(node) {
      tick();
      if (node.k === 'num') return node.v;
      if (node.k === 'str') return node.v;
      if (node.k === 'char') return node.v;
      if (node.k === 'var') {
        if (!(node.name in vars)) throw new Error(`ตัวแปร "${node.name}" ยังไม่ถูกประกาศ`);
        return vars[node.name].value;
      }
      if (node.k === 'unary') {
        if (node.op === '&') {
          if (node.expr.k !== 'var') throw new Error('ใช้ & ได้เฉพาะหน้าตัวแปร');
          return { __addr: node.expr.name };
        }
        const v = evalExpr(node.expr);
        if (node.op === '-') return -Number(v);
        if (node.op === '+') return +Number(v);
        if (node.op === '!') return v ? 0 : 1;
      }
      if (node.k === 'pre') {
        const name = node.target.name;
        if (!(name in vars)) throw new Error(`ตัวแปร "${name}" ยังไม่ถูกประกาศ`);
        const nextV = Number(vars[name].value) + (node.op === '++' ? 1 : -1);
        vars[name] = coerce(vars[name].type, nextV);
        return vars[name].value;
      }
      if (node.k === 'post') {
        const name = node.target.name;
        if (!(name in vars)) throw new Error(`ตัวแปร "${name}" ยังไม่ถูกประกาศ`);
        const oldV = vars[name].value;
        const nextV = Number(oldV) + (node.op === '++' ? 1 : -1);
        vars[name] = coerce(vars[name].type, nextV);
        return oldV;
      }
      if (node.k === 'assign') {
        const name = node.left.name;
        if (!(name in vars)) throw new Error(`ตัวแปร "${name}" ยังไม่ถูกประกาศ`);
        const rv = evalExpr(node.right);
        const cur = Number(vars[name].value) || 0;
        let out = rv;
        if (node.op === '+=') out = cur + Number(rv);
        else if (node.op === '-=') out = cur - Number(rv);
        else if (node.op === '*=') out = cur * Number(rv);
        else if (node.op === '/=') {
          if (Number(rv) === 0) throw new Error('หารด้วยศูนย์ไม่ได้');
          out = vars[name].type === 'int' ? Math.trunc(cur / Number(rv)) : cur / Number(rv);
        } else if (node.op === '%=') {
          if (Number(rv) === 0) throw new Error('หารเอาเศษด้วยศูนย์ไม่ได้');
          out = Math.trunc(cur) % Math.trunc(Number(rv));
        }
        vars[name] = coerce(vars[name].type, out);
        return vars[name].value;
      }
      if (node.k === 'bin') {
        if (node.op === '&&') return evalExpr(node.left) && evalExpr(node.right) ? 1 : 0;
        if (node.op === '||') return evalExpr(node.left) || evalExpr(node.right) ? 1 : 0;
        const l = evalExpr(node.left);
        const r = evalExpr(node.right);
        if (node.op === '+') return Number(l) + Number(r);
        if (node.op === '-') return Number(l) - Number(r);
        if (node.op === '*') return Number(l) * Number(r);
        if (node.op === '/') {
          if (Number(r) === 0) throw new Error('หารด้วยศูนย์ไม่ได้');
          const bothInt = Number.isInteger(l) && Number.isInteger(r);
          return bothInt ? Math.trunc(l / r) : l / r;
        }
        if (node.op === '%') {
          if (Number(r) === 0) throw new Error('หารเอาเศษด้วยศูนย์ไม่ได้');
          return Math.trunc(l) % Math.trunc(r);
        }
        if (node.op === '==') return l == r ? 1 : 0;
        if (node.op === '!=') return l != r ? 1 : 0;
        if (node.op === '<') return Number(l) < Number(r) ? 1 : 0;
        if (node.op === '<=') return Number(l) <= Number(r) ? 1 : 0;
        if (node.op === '>') return Number(l) > Number(r) ? 1 : 0;
        if (node.op === '>=') return Number(l) >= Number(r) ? 1 : 0;
      }
      if (node.k === 'call') {
        if (node.name === 'printf') {
          const args = node.args.map(evalExpr);
          if (args.length) output.push(formatPrintf(args[0], args.slice(1)));
          return 0;
        }
        if (node.name === 'scanf') {
          const args = node.args.map(evalExpr);
          const fmt = String(args[0] || '');
          const specs = fmt.match(/%[dfcs]/g) || [];
          for (let k = 1; k < args.length; k++) {
            const ref = args[k];
            if (!ref || !ref.__addr) throw new Error('ใน scanf ต้องใส่เครื่องหมาย & หน้าชื่อตัวแปร');
            const name = ref.__addr;
            if (!(name in vars)) throw new Error(`ตัวแปร "${name}" ยังไม่ถูกประกาศ`);
            const rawTok = stdinTokens[stdinIdx++];
            if (rawTok === undefined) throw new Error(`ข้อมูลป้อนเข้า (stdin) ไม่เพียงพอสำหรับ scanf ตัวแปร "${name}"`);
            const sp = specs[k - 1] || '%d';
            if (sp === '%c') vars[name] = coerce('char', rawTok[0]);
            else if (sp === '%f') vars[name] = coerce(vars[name].type, parseFloat(rawTok));
            else vars[name] = coerce(vars[name].type, parseInt(rawTok, 10));
          }
          return args.length - 1;
        }
        throw new Error(`ยังไม่รองรับฟังก์ชัน "${node.name}()" ใน Mini C Playground`);
      }
      return 0;
    }

    function execStmt(node) {
      tick();
      if (!node || node.k === 'empty') return null;
      if (node.k === 'block') {
        for (const st of node.body) {
          const sig = execStmt(st);
          if (sig === BREAK || sig === CONT || sig === RET) return sig;
        }
        return null;
      }
      if (node.k === 'decl') {
        for (const d of node.decls) {
          const val = d.init ? evalExpr(d.init) : 0;
          vars[d.name] = coerce(node.dtype, val);
        }
        return null;
      }
      if (node.k === 'expr') { evalExpr(node.expr); return null; }
      if (node.k === 'if') {
        if (evalExpr(node.cond)) return execStmt(node.thenB);
        if (node.elseB) return execStmt(node.elseB);
        return null;
      }
      if (node.k === 'while') {
        while (evalExpr(node.cond)) {
          tick();
          const sig = execStmt(node.body);
          if (sig === BREAK) break;
          if (sig === RET) return RET;
        }
        return null;
      }
      if (node.k === 'dowhile') {
        do {
          tick();
          const sig = execStmt(node.body);
          if (sig === BREAK) break;
          if (sig === RET) return RET;
        } while (evalExpr(node.cond));
        return null;
      }
      if (node.k === 'for') {
        if (node.init) execStmt(node.init);
        while (!node.cond || evalExpr(node.cond)) {
          tick();
          const sig = execStmt(node.body);
          if (sig === BREAK) break;
          if (sig === RET) return RET;
          if (node.upd) evalExpr(node.upd);
        }
        return null;
      }
      if (node.k === 'break') return BREAK;
      if (node.k === 'continue') return CONT;
      if (node.k === 'return') return RET;
      return null;
    }

    execStmt(ast);
    return { output: output.join(''), vars };
  }

  function setupPlayground(root) {
    const unit = parseInt(root.dataset.unit || '5', 10) || 5;
    const preset = STARTER_CODE[unit] || STARTER_CODE[5];
    const trackUrl = root.dataset.trackUrl || '';
    let tracked = false;

    root.innerHTML = `
      <div class="card border border-2 border-dark-subtle shadow-sm">
        <div class="card-header bg-dark text-white d-flex flex-wrap justify-content-between align-items-center gap-2 py-2">
          <span class="fw-bold small"><i class="bi bi-terminal-fill text-success me-2"></i>Mini C Playground (ทดลองแก้โค้ดแล้วรันได้ทันทีบนเบราว์เซอร์)</span>
          <div class="d-flex gap-2">
            <button type="button" class="btn btn-sm btn-outline-light py-0 px-2" data-role="pg-reset"><i class="bi bi-arrow-counterclockwise me-1"></i>รีเซ็ตตัวอย่าง</button>
            <button type="button" class="btn btn-sm btn-success fw-bold py-0 px-3" data-role="pg-run"><i class="bi bi-play-fill me-1"></i>รันโค้ดจำลอง</button>
          </div>
        </div>
        <div class="card-body p-3">
          <div class="row g-3">
            <div class="col-lg-7">
              <label class="form-label small fw-bold mb-1">โค้ดภาษาซี (ลองเปลี่ยนตัวเลข/เงื่อนไขได้เลย)</label>
              <textarea class="form-control font-monospace bg-dark text-light" rows="8" spellcheck="false" data-role="pg-code" style="font-size:0.86rem; line-height:1.5;">${esc(preset.code)}</textarea>
              <div class="mt-2">
                <label class="form-label small fw-bold mb-1 text-secondary">ข้อมูลป้อนเข้า (stdin สำหรับคำสั่ง scanf — คั่นด้วยช่องว่าง)</label>
                <input type="text" class="form-control form-control-sm font-monospace" data-role="pg-stdin" value="${esc(preset.stdin)}" placeholder="เช่น 10 25">
              </div>
            </div>
            <div class="col-lg-5">
              <div class="small fw-bold mb-1"><i class="bi bi-display me-1"></i>ผลลัพธ์หน้าจอ (Console Output)</div>
              <pre class="bg-black text-success rounded p-2 mb-2" style="min-height:145px; max-height:220px; overflow:auto; font-size:0.86rem;" data-role="pg-out">// กด "รันโค้ดจำลอง" เพื่อดูผลลัพธ์</pre>
              <div class="small fw-bold text-primary mb-1"><i class="bi bi-memory me-1"></i>ค่าตัวแปรสุดท้าย (RAM)</div>
              <div class="d-flex flex-wrap gap-1" data-role="pg-vars"><span class="small text-muted">-</span></div>
            </div>
          </div>
        </div>
      </div>
    `;

    const codeEl = root.querySelector('[data-role="pg-code"]');
    const stdinEl = root.querySelector('[data-role="pg-stdin"]');
    const outEl = root.querySelector('[data-role="pg-out"]');
    const varsEl = root.querySelector('[data-role="pg-vars"]');

    root.querySelector('[data-role="pg-reset"]')?.addEventListener('click', () => {
      if (codeEl) codeEl.value = preset.code;
      if (stdinEl) stdinEl.value = preset.stdin;
    });

    root.querySelector('[data-role="pg-run"]')?.addEventListener('click', () => {
      if (trackUrl && !tracked) {
        tracked = true;
        const fd = new FormData();
        fd.append('action', 'anim');
        fetch(trackUrl, { method: 'POST', headers: { 'X-CSRFToken': getCsrf() }, body: fd }).catch(() => {});
      }
      try {
        const res = runMiniC(codeEl ? codeEl.value : '', stdinEl ? stdinEl.value : '');
        if (outEl) {
          outEl.className = 'bg-black text-success rounded p-2 mb-2';
          outEl.textContent = res.output || '(รันสำเร็จ — ไม่มีข้อความแสดงออกหน้าจอ)';
        }
        if (varsEl) {
          const keys = Object.keys(res.vars || {});
          varsEl.innerHTML = keys.length
            ? keys.map(k => `<span class="badge bg-primary-subtle text-primary-emphasis border border-primary-subtle font-monospace">${esc(res.vars[k].type)} ${esc(k)} = ${esc(res.vars[k].value)}</span>`).join('')
            : '<span class="small text-muted">ไม่มีตัวแปร</span>';
        }
      } catch (err) {
        if (outEl) {
          outEl.className = 'bg-danger-subtle text-danger-emphasis border border-danger rounded p-2 mb-2';
          outEl.textContent = 'ข้อผิดพลาด: ' + (err && err.message ? err.message : String(err));
        }
      }
    });
  }

  window.ClangMiniPlayground = { runMiniC };
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-clang-playground]').forEach(setupPlayground);
  });
})();
