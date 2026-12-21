/**
 * Small, dependency-free C syntax tokenizer used by the evidence view.
 * It is intentionally line-oriented and lossless: concatenating every token's
 * text reproduces the exact source line. Comments stay as whole tokens so the
 * renderer can turn SSY identifiers and Doxygen tags inside them into
 * accessible buttons without ever rewriting code text.
 */
export type SyntaxTokenType =
  | 'plain'
  | 'comment'
  | 'keyword'
  | 'type'
  | 'literal'
  | 'constant'
  | 'func'
  | 'number'
  | 'string'
  | 'preprocessor'
  | 'punct'
  | 'operator';

export interface SyntaxToken {
  type: SyntaxTokenType;
  text: string;
}

const TYPES = new Set([
  'void', 'char', 'short', 'int', 'long', 'float', 'double', 'signed', 'unsigned',
  'bool', 'uint8_t', 'uint16_t', 'uint32_t', 'uint64_t', 'int8_t', 'int16_t',
  'int32_t', 'int64_t', 'size_t', 'ssize_t', 'ptrdiff_t', 'intptr_t', 'uintptr_t',
  'FILE', 'bool', 'AdmStatus',
]);

const KEYWORDS = new Set([
  'auto', 'break', 'case', 'const', 'continue', 'default', 'do', 'else', 'enum',
  'extern', 'for', 'goto', 'if', 'inline', 'register', 'restrict', 'return',
  'sizeof', 'static', 'struct', 'switch', 'typedef', 'union', 'volatile', 'while',
  '_Bool', '_Static_assert', '_Alignof',
]);

const LITERALS = new Set(['true', 'false', 'NULL', 'nullptr']);

function classifyWord(word: string, nextChar: string): SyntaxTokenType {
  if (LITERALS.has(word)) return 'literal';
  if (TYPES.has(word) || /^Adm[A-Z]\w*$/.test(word) || (word.endsWith('_t') && word.length > 2 && /^[a-z]/.test(word))) return 'type';
  if (KEYWORDS.has(word)) return 'keyword';
  if (/^[A-Z][A-Z0-9_]*_[A-Z0-9_]+$/.test(word) || /^[A-Z][A-Z0-9]{2,}$/.test(word)) return 'constant';
  if (word === 'pow' || word === 'fabs' || word === 'memset' || word === 'memcpy') return 'func';
  if (nextChar === '(') return 'func';
  return 'plain';
}

export function tokenizeSource(source: string): SyntaxToken[][] {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const result: SyntaxToken[][] = [];
  let inBlock = false;

  for (const line of lines) {
    const tokens: SyntaxToken[] = [];
    const push = (type: SyntaxTokenType, text: string) => {
      if (!text) return;
      const last = tokens[tokens.length - 1];
      if (last && last.type === type && (type === 'plain' || type === 'comment')) last.text += text;
      else tokens.push({ type, text });
    };
    if (line.length === 0) {
      result.push(tokens);
      continue;
    }
    const isPreprocLine = !inBlock && /^\s*#/.test(line);
    let pos = 0;
    while (pos < line.length) {
      if (inBlock) {
        const close = line.indexOf('*/', pos);
        if (close === -1) {
          push('comment', line.slice(pos));
          pos = line.length;
        } else {
          push('comment', line.slice(pos, close + 2));
          pos = close + 2;
          inBlock = false;
        }
        continue;
      }
      const ch = line[pos];
      // block comment start
      if (ch === '/' && line[pos + 1] === '*') {
        const close = line.indexOf('*/', pos + 2);
        if (close === -1) {
          push('comment', line.slice(pos));
          inBlock = true;
          pos = line.length;
        } else {
          push('comment', line.slice(pos, close + 2));
          pos = close + 2;
        }
        continue;
      }
      // line comment
      if (ch === '/' && line[pos + 1] === '/') {
        push('comment', line.slice(pos));
        pos = line.length;
        continue;
      }
      // whitespace
      if (/\s/.test(ch)) {
        let end = pos + 1;
        while (end < line.length && /\s/.test(line[end])) end++;
        push('plain', line.slice(pos, end));
        pos = end;
        continue;
      }
      // preprocessor directive keyword at the first non-space position
      if (isPreprocLine && ch === '#' && /^#\s*[A-Za-z_]+/.exec(line.slice(pos))) {
        const m = /^#\s*[A-Za-z_]+/.exec(line.slice(pos))![0];
        push('preprocessor', m);
        pos += m.length;
        continue;
      }
      // string / char literal
      if (ch === '"' || ch === "'") {
        let end = pos + 1;
        while (end < line.length) {
          if (line[end] === '\\') {
            end += 2;
            continue;
          }
          if (line[end] === ch) {
            end++;
            break;
          }
          end++;
        }
        push('string', line.slice(pos, Math.min(end, line.length)));
        pos = Math.min(end, line.length);
        continue;
      }
      // number
      if (/[0-9]/.test(ch) || (ch === '.' && /[0-9]/.test(line[pos + 1] ?? ''))) {
        const m = /^(?:0[xX][0-9a-fA-F]+[uUlL]*|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?[uUlLfF]*|\.\d+(?:[eE][+-]?\d+)?[fFlL]*)/.exec(line.slice(pos));
        if (m) {
          push('number', m[0]);
          pos += m[0].length;
          continue;
        }
      }
      // identifier
      if (/[A-Za-z_]/.test(ch)) {
        const m = /^[A-Za-z_]\w*/.exec(line.slice(pos))!;
        const word = m[0];
        let k = pos + word.length;
        while (k < line.length && /\s/.test(line[k])) k++;
        push(classifyWord(word, line[k] ?? ''), word);
        pos += word.length;
        continue;
      }
      // brackets and separators
      if ('{}()[];,'.includes(ch)) {
        push('punct', ch);
        pos++;
        continue;
      }
      // operators
      const op = /^(?:<<=|>>=|->|\+\+|--|&&|\|\||==|!=|<=|>=|<<|>>|\+=|-=|\*=|\/=|%=|&=|\|=|\^=|[+\-*/%&|^~!<>=?:.])/.exec(line.slice(pos));
      if (op) {
        push('operator', op[0]);
        pos += op[0].length;
        continue;
      }
      push('plain', ch);
      pos++;
    }
    result.push(tokens);
  }
  return result;
}
