from dataclasses import dataclass, field

@dataclass
class SelectItem:
    expr: object
    alias: str = None

    def to_dict(self):
        return {
            "node": "SelectItem",
            "expr": self.expr.to_dict() if hasattr(self.expr, "to_dict") else self.expr,
            "alias": self.alias,
        }

@dataclass
class OrderByItem:
    expr: object
    direction: str = "ASC"

    def to_dict(self):
        return {
            "node": "OrderByItem",
            "expr": self.expr.to_dict(),
            "direction": self.direction,
        }

@dataclass
class SelectStmt:
    columns: list
    table: str
    where: object = None
    order_by: list = field(default_factory=list)
    limit: int = None
    explain: bool = False
    line: int = 1
    col: int = 1

    def to_dict(self):
        return {
            "node": "SelectStmt",
            "explain": self.explain,
            "columns": [c.to_dict() if hasattr(c, "to_dict") else c for c in self.columns],
            "table": self.table,
            "where": self.where.to_dict() if self.where else None,
            "order_by": [o.to_dict() for o in self.order_by],
            "limit": self.limit,
        }

@dataclass
class BinaryOp:
    op: str
    left: object
    right: object
    line: int = 1
    col: int = 1

    def to_dict(self):
        return {
            "node": "BinaryOp",
            "op": self.op,
            "left": self.left.to_dict(),
            "right": self.right.to_dict(),
        }

@dataclass
class UnaryOp:
    op: str
    operand: object
    line: int = 1
    col: int = 1

    def to_dict(self):
        return {
            "node": "UnaryOp",
            "op": self.op,
            "operand": self.operand.to_dict(),
        }

@dataclass
class Identifier:
    name: str
    line: int = 1
    col: int = 1

    def to_dict(self):
        return {"node": "Identifier", "name": self.name}

@dataclass
class Literal:
    value: object
    data_type: str
    line: int = 1
    col: int = 1

    def to_dict(self):
        return {"node": "Literal", "value": self.value, "type": self.data_type}

@dataclass
class Star:
    line: int = 1
    col: int = 1

    def to_dict(self):
        return {"node": "Star"}
