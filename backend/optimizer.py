from copy import deepcopy

from .ast_nodes import BinaryOp, Literal, Star, UnaryOp
from .errors import MiniSQLError
from .expressions import eval_expr, expr_label


LITERAL_TYPES = {type(None): "NULL", bool: "BOOL", int: "INT", float: "FLOAT", str: "STRING"}
BOOLEAN_IDENTITIES = {"AND": True, "OR": False}


class Optimizer:
    def __init__(self):
        self.log = []

    def optimize(self, stmt):
        optimized = deepcopy(stmt)
        self.log = []
        if optimized.where is not None:
            optimized.where = self.fold_expr(optimized.where)

        rejects_all = isinstance(optimized.where, Literal) and optimized.where.value is not True
        if not rejects_all:
            for item in optimized.order_by:
                item.expr = self.fold_expr(item.expr)

        if not rejects_all and optimized.limit != 0:
            for item in optimized.columns:
                if not isinstance(item.expr, Star):
                    item.expr = self.fold_expr(item.expr)

        return optimized, self.log

    def fold_expr(self, node):
        if isinstance(node, UnaryOp):
            node.operand = self.fold_expr(node.operand)
            if isinstance(node.operand, Literal):
                return self.fold_constant(node)

        if isinstance(node, BinaryOp):
            node.left = self.fold_expr(node.left)
            identity = BOOLEAN_IDENTITIES.get(node.op)
            if identity is not None and isinstance(node.left, Literal) and node.left.data_type == "BOOL":
                if node.left.value is not identity:
                    constant = "TRUE" if node.left.value else "FALSE"
                    return self.record(f"Short-circuited {node.op} with {constant}", node, node.left)
                node.right = self.fold_expr(node.right)
                return self.record("Simplified", node, node.right)

            node.right = self.fold_expr(node.right)
            if isinstance(node.left, Literal) and isinstance(node.right, Literal):
                return self.fold_constant(node)
            if identity is not None and isinstance(node.right, Literal) and node.right.value is identity:
                return self.record("Simplified", node, node.left)

        return node

    def fold_constant(self, node):
        try:
            value = eval_expr(node, {})
            replacement = Literal(value, LITERAL_TYPES[type(value)], node.line, node.col)
            return self.record("Constant folded", node, replacement)
        except (MiniSQLError, ValueError):
            # Leave failing arithmetic and integers too large to display for runtime.
            return node

    def record(self, action, original, replacement):
        self.log.append(f"{action} {expr_label(original)} -> {expr_label(replacement)}")
        return replacement
