#
#
import re
import typing
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union
from urllib import request

from pyshacl.rdfutil.load import path_from_uri

if typing.TYPE_CHECKING:
    from pyduktape2 import DuktapeContext

_JS_IDENT = r'(?:[^\W\d]|\$)[\w$\u200c\u200d]*'
_JS_IDENT_RE = re.compile(_JS_IDENT)
_JS_NUMBER_RE = re.compile(
    r'0[xXbBoO][0-9a-fA-F_]+|[0-9][0-9_]*(?:\.[0-9_]*)?(?:[eE][+-]?[0-9_]+)?|\.[0-9][0-9_]*(?:[eE][+-]?[0-9_]+)?'
)
_REGEX_PREFIX_KEYWORDS = {
    'return',
    'throw',
    'case',
    'in',
    'instanceof',
    'typeof',
    'void',
    'delete',
    'new',
    'yield',
    'await',
    'else',
    'do',
    'of',
}
_CTRL_HEADER_KEYWORDS = {'if', 'while', 'for', 'with'}
_BLOCK_PREFIX_KEYWORDS = {'else', 'do', 'try', 'finally'}

JS_FN_RE1 = re.compile(rf'(?<![.\w$\u200c\u200d])function\s+({_JS_IDENT})\s*\(([^)]*)\)\s*\{{', re.MULTILINE)
JS_FN_RE2 = re.compile(
    rf'(?<![.\w$\u200c\u200d])(?:let|const|var)\s+({_JS_IDENT})\s*=\s*function(?:\s+{_JS_IDENT})?\s*\(([^)]*)\)\s*\{{',
    re.MULTILINE,
)
JS_FN_RE = re.compile(
    rf'(?<![.\w$\u200c\u200d])(?:let|const|var)\s+({_JS_IDENT})\s*=\s*function(?:\s+{_JS_IDENT})?\s*\(([^)]*)\)\s*\{{'
    rf'|(?<![.\w$\u200c\u200d])function\s+({_JS_IDENT})\s*\(([^)]*)\)\s*\{{',
    re.MULTILINE,
)


def get_js_from_web(url: str):
    """

    :param url:
    :type url: str
    :return:
    """
    headers = {'Accept': 'application/javascript, text/javascript, application/ecmascript, text/ecmascript,text/plain'}
    r = request.Request(url, headers=headers)
    resp = request.urlopen(r)
    code = resp.getcode()
    if not (200 <= code <= 210):
        raise RuntimeError("Cannot pull JS Library URL from the web: {}, code: {}".format(url, str(code)))
    return resp


def get_js_from_file(filepath: str):
    if filepath.startswith("file:"):
        _file_path = path_from_uri(filepath)
    else:
        _file_path = Path(filepath)
    f = open(_file_path, "rb")
    return f


def _can_start_regex(prev_token: Optional[Tuple[str, str]]) -> bool:
    if prev_token is None:
        return True
    kind, val = prev_token
    if kind in ('VALUE', 'INCDEC'):
        return False
    if kind == 'IDENT':
        return val in _REGEX_PREFIX_KEYWORDS
    return True


def _brace_opens_object_literal(prev_token: Optional[Tuple[str, str]]) -> bool:
    if prev_token is None:
        return False
    kind, val = prev_token
    if kind == 'IDENT':
        return val in _REGEX_PREFIX_KEYWORDS and val not in _BLOCK_PREFIX_KEYWORDS
    if kind == 'PUNCT':
        return val not in (';', '{', '}', 'CTRL_PAREN')
    return False


def _strip_js_comments_and_strings(content: Union[bytes, str]) -> str:
    text = content.decode('utf-8') if isinstance(content, (bytes, bytearray)) else str(content)
    n = len(text)
    i = 0
    out: List[str] = []
    prev_token: Optional[Tuple[str, str]] = None
    paren_stack: List[bool] = []
    brace_stack: List[bool] = []
    template_brace_depths: List[int] = []

    def _scan_template_body(pos: int) -> Tuple[int, bool]:
        """Scan template literal characters from pos until closing backtick or `${`.
        Returns (new_pos, entered_expr)."""
        while pos < n:
            ch = text[pos]
            if ch == '\\':
                if text.startswith('\\\r\n', pos):
                    pos += 3
                else:
                    pos += 2
            elif ch == '`':
                return pos + 1, False
            elif ch == '$' and pos + 1 < n and text[pos + 1] == '{':
                return pos + 2, True
            else:
                pos += 1
        return pos, False

    while i < n:
        ch = text[i]

        # Whitespace
        if ch.isspace():
            out.append(ch)
            i += 1
            continue

        # Line comment: // ...
        if ch == '/' and i + 1 < n and text[i + 1] == '/':
            i += 2
            while i < n and text[i] not in '\r\n\u2028\u2029':
                i += 1
            out.append(' ')
            continue

        # Block comment: /* ... */
        if ch == '/' and i + 1 < n and text[i + 1] == '*':
            end = text.find('*/', i + 2)
            if end == -1:
                comment_body = text[i:]
                i = n
            else:
                comment_body = text[i : end + 2]
                i = end + 2
            newlines = ''.join(c for c in comment_body if c in '\r\n')
            out.append(' ' + newlines + ' ' if newlines else ' ')
            continue

        # Single- or double-quoted string literal (with escaped CRLF continuation support)
        if ch in ('"', "'"):
            quote = ch
            i += 1
            while i < n:
                c = text[i]
                if c == '\\':
                    if text.startswith('\\\r\n', i):
                        i += 3
                    else:
                        i += 2
                elif c == quote:
                    i += 1
                    break
                elif c in '\r\n':
                    break
                else:
                    i += 1
            out.append('""')
            prev_token = ('VALUE', '""')
            continue

        # Template literal: `...` (with nested ${ ... } expression support)
        if ch == '`':
            i, entered_expr = _scan_template_body(i + 1)
            out.append('""')
            if entered_expr:
                template_brace_depths.append(len(brace_stack))
                out.append(' ')
                prev_token = ('PUNCT', '${')
            else:
                prev_token = ('VALUE', '""')
            continue

        # RegExp literal vs division operator
        if ch == '/':
            if _can_start_regex(prev_token):
                i += 1
                in_char_class = False
                while i < n:
                    c = text[i]
                    if c == '\\':
                        i += 2
                    elif c == '[':
                        in_char_class = True
                        i += 1
                    elif c == ']' and in_char_class:
                        in_char_class = False
                        i += 1
                    elif c == '/' and not in_char_class:
                        i += 1
                        while i < n and (text[i].isalnum() or text[i] in '_$'):
                            i += 1
                        break
                    elif c in '\r\n\u2028\u2029':
                        break
                    else:
                        i += 1
                out.append('0')
                prev_token = ('VALUE', '0')
                continue
            if i + 1 < n and text[i + 1] == '=':
                out.append('/=')
                i += 2
                prev_token = ('PUNCT', '/=')
            else:
                out.append('/')
                i += 1
                prev_token = ('PUNCT', '/')
            continue

        # Identifiers and keywords (Unicode-aware)
        ident_m = _JS_IDENT_RE.match(text, i)
        if ident_m is not None:
            word = ident_m.group(0)
            out.append(word)
            i = ident_m.end()
            prev_token = ('IDENT', word)
            continue

        # Numeric literals
        num_m = _JS_NUMBER_RE.match(text, i)
        if num_m is not None:
            num = num_m.group(0)
            out.append(num)
            i = num_m.end()
            prev_token = ('VALUE', num)
            continue

        # Increment / decrement operators
        if text.startswith('++', i) or text.startswith('--', i):
            op = text[i : i + 2]
            out.append(op)
            i += 2
            prev_token = ('INCDEC', op)
            continue

        # Delimiters affecting RegExp-vs-division context
        if ch == '(':
            is_ctrl = prev_token is not None and prev_token[0] == 'IDENT' and prev_token[1] in _CTRL_HEADER_KEYWORDS
            paren_stack.append(is_ctrl)
            out.append('(')
            i += 1
            prev_token = ('PUNCT', '(')
            continue

        if ch == ')':
            is_ctrl = paren_stack.pop() if paren_stack else False
            out.append(')')
            i += 1
            prev_token = ('PUNCT', 'CTRL_PAREN') if is_ctrl else ('VALUE', ')')
            continue

        if ch == '{':
            brace_stack.append(_brace_opens_object_literal(prev_token))
            out.append('{')
            i += 1
            prev_token = ('PUNCT', '{')
            continue

        if ch == '}':
            if template_brace_depths and len(brace_stack) == template_brace_depths[-1]:
                template_brace_depths.pop()
                i, entered_expr = _scan_template_body(i + 1)
                out.append(' ""')
                if entered_expr:
                    template_brace_depths.append(len(brace_stack))
                    out.append(' ')
                    prev_token = ('PUNCT', '${')
                else:
                    prev_token = ('VALUE', '""')
                continue
            is_obj = brace_stack.pop() if brace_stack else False
            out.append('}')
            i += 1
            prev_token = ('VALUE', '}') if is_obj else ('PUNCT', '}')
            continue

        if ch == ']':
            out.append(']')
            i += 1
            prev_token = ('VALUE', ']')
            continue

        # Other punctuation / operators
        out.append(ch)
        i += 1
        prev_token = ('PUNCT', ch)

    return ''.join(out)


def _parse_params(raw_params: str) -> tuple:
    return tuple(p for p in (param.strip() for param in raw_params.split(',')) if p)


def extract_functions(content: Union[bytes, str]):
    stripped = _strip_js_comments_and_strings(content)
    declared_fns: Dict[str, tuple] = {}
    assigned_fns: Dict[str, tuple] = {}
    for m in JS_FN_RE.finditer(stripped):
        var_name = m.group(1)
        if var_name is not None:
            assigned_fns[var_name] = _parse_params(m.group(2))
        else:
            declared_fns[m.group(3)] = _parse_params(m.group(4))
    declared_fns.update(assigned_fns)
    return declared_fns


def load_into_context(context: 'DuktapeContext', location: str):
    f = None
    try:
        if location.startswith("http:") or location.startswith("https:"):
            f = get_js_from_web(location)
        else:
            f = get_js_from_file(location)
        contents = f.read()
    finally:
        if f:
            f.close()
    fns = extract_functions(contents)
    context.eval_js(contents)
    return fns
