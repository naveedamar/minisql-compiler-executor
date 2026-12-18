class MiniSQLError(Exception):
    def __init__(self, phase, message, line=None, col=None, suggestions=None):
        self.phase = phase
        self.message = message
        self.line = line
        self.col = col
        self.suggestions = suggestions or []
        super().__init__(self.format())

    def format(self):
        pos = f" (line {self.line}, col {self.col})" if self.line is not None and self.col is not None else ""
        hint = f" Did you mean: {', '.join(self.suggestions)}?" if self.suggestions else ""
        return f"[{self.phase} Error]{pos}: {self.message}{hint}"

    def to_dict(self):
        return {
            "phase": self.phase,
            "message": self.message,
            "line": self.line,
            "col": self.col,
            "suggestions": self.suggestions,
        }
