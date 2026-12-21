from dataclasses import dataclass
from .errors import MiniSQLError

KEYWORDS = {
    "SELECT", "FROM", "WHERE", "ORDER", "BY", "LIMIT",
    "AND", "OR", "NOT", "ASC", "DESC", "AS", "EXPLAIN",
    "TRUE", "FALSE", "NULL",
}
DOUBLE_OPERATORS = {"<=", ">=", "!=", "<>"}
SINGLE_TOKENS = set("=<>+-*/%(),;")

@dataclass
class Token:
    type: str
    value: object
    lexeme: str
    line: int
    col: int

    def to_dict(self):
        return {
            "type": self.type,
            "value": self.value,
            "lexeme": self.lexeme,
            "line": self.line,
            "col": self.col,
        }

def tokenize(source):
    tokens = []
    i = 0
    n = len(source)
    line = 1
    col = 1

    while i < n:
        ch = source[i]

        if ch in (" ", "\t"):
            i += 1
            col += 1
            continue

        if ch in "\r\n":
            i += 2 if source.startswith("\r\n", i) else 1
            line += 1
            col = 1
            continue

        if ch == "-" and i + 1 < n and source[i + 1] == "-":
            while i < n and source[i] not in "\r\n":
                i += 1
                col += 1
            continue

        start_line, start_col = line, col

        if ch.isalpha() or ch == "_":
            start = i
            while i < n and (source[i].isalnum() or source[i] == "_"):
                i += 1
                col += 1
            lexeme = source[start:i]
            upper = lexeme.upper()
            if upper in KEYWORDS:
                tokens.append(Token(upper, upper, lexeme, start_line, start_col))
            else:
                tokens.append(Token("IDENT", lexeme, lexeme, start_line, start_col))
            continue

        if ch.isdecimal() or (ch == "." and i + 1 < n and source[i + 1].isdecimal()):
            start = i
            has_dot = False
            while i < n and (source[i].isdecimal() or (source[i] == "." and not has_dot)):
                if source[i] == ".":
                    has_dot = True
                i += 1
                col += 1
            lexeme = source[start:i]
            if i < n and source[i] == ".":
                raise MiniSQLError("Lexical", "Numeric literal has more than one decimal point", line, col)
            if i < n and (source[i].isalpha() or source[i] == "_"):
                if source[i] in "eE" and i + 1 < n and (
                    source[i + 1].isdecimal() or source[i + 1] in "+-"
                ):
                    message = "Scientific notation is not supported in SQL numeric literals"
                else:
                    message = "Expected a separator after numeric literal"
                raise MiniSQLError("Lexical", message, line, col)
            try:
                value = float(lexeme) if has_dot else int(lexeme)
            except ValueError as err:
                raise MiniSQLError("Lexical", "Invalid numeric literal", start_line, start_col) from err
            tokens.append(Token("NUMBER", value, lexeme, start_line, start_col))
            continue

        if ch in ("'", '"'):
            start = i
            quote = ch
            i += 1
            col += 1
            buf = []
            closed = False
            while i < n:
                c = source[i]
                if c == quote:
                    if i + 1 < n and source[i + 1] == quote:
                        buf.append(quote)
                        i += 2
                        col += 2
                        continue
                    closed = True
                    i += 1
                    col += 1
                    break
                if c in "\r\n":
                    end = i + (2 if source.startswith("\r\n", i) else 1)
                    buf.append(source[i:end])
                    i = end
                    line += 1
                    col = 1
                    continue
                buf.append(c)
                i += 1
                col += 1
            if not closed:
                raise MiniSQLError("Lexical", "Unterminated string literal", start_line, start_col)
            val = "".join(buf)
            tokens.append(Token("STRING", val, source[start:i], start_line, start_col))
            continue

        two = source[i:i + 2]
        if two in DOUBLE_OPERATORS:
            tokens.append(Token(two, two, two, start_line, start_col))
            i += 2
            col += 2
            continue

        if ch in SINGLE_TOKENS:
            tokens.append(Token(ch, ch, ch, start_line, start_col))
            i += 1
            col += 1
            continue

        if ch == "!":
            raise MiniSQLError("Lexical", "Expected '=' after '!' to form '!='", start_line, start_col)
        raise MiniSQLError("Lexical", f"Illegal character {ch!r}", start_line, start_col)

    tokens.append(Token("EOF", None, "", line, col))
    return tokens
