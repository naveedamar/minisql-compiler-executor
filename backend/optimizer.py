from copy import deepcopy

from .ast_nodes import BinaryOp, Literal, Star, UnaryOp
from .errors import MiniSQLError
from .expressions import eval_expr, expr_label


LITERAL_TYPES = {type(None): "NULL", bool: "BOOL", int: "INT", float: "FLOAT", str: "STRING"}
BOOLEAN_IDENTITIES = {"AND": True, "OR": False}


class Optimizer:
    def __init__(self):
        self.log = []
        self.steps = []

    def optimize(self, stmt):
        optimized = deepcopy(stmt)
        self.log = []
        self.steps = []
        if optimized.where is not None:
            optimized.where = self.fold_expr(optimized.where, ("where",))

        rejects_all = isinstance(optimized.where, Literal) and optimized.where.value is not True
        if not rejects_all:
            for index, item in enumerate(optimized.order_by):
                item.expr = self.fold_expr(item.expr, ("order_by", index, "expr"))

        if not rejects_all and optimized.limit != 0:
            for index, item in enumerate(optimized.columns):
                if not isinstance(item.expr, Star):
                    item.expr = self.fold_expr(item.expr, ("columns", index, "expr"))

        return optimized, self.log

    def fold_expr(self, node, path=()):
        if isinstance(node, UnaryOp):
            node.operand = self.fold_expr(node.operand, (*path, "operand"))
            if isinstance(node.operand, Literal):
                return self.fold_constant(node, path)

        if isinstance(node, BinaryOp):
            node.left = self.fold_expr(node.left, (*path, "left"))
            identity = BOOLEAN_IDENTITIES.get(node.op)
            if identity is not None and isinstance(node.left, Literal) and node.left.data_type == "BOOL":
                if node.left.value is not identity:
                    constant = "TRUE" if node.left.value else "FALSE"
                    return self.record(
                        "boolean_short_circuit", f"Short-circuited {node.op} with {constant}", node, node.left, path
                    )
                node.right = self.fold_expr(node.right, (*path, "right"))
                return self.record("boolean_identity", "Simplified", node, node.right, path)

            node.right = self.fold_expr(node.right, (*path, "right"))
            if isinstance(node.left, Literal) and isinstance(node.right, Literal):
                return self.fold_constant(node, path)
            if identity is not None and isinstance(node.right, Literal) and node.right.value is identity:
                return self.record("boolean_identity", "Simplified", node, node.left, path)

        return node

    def fold_constant(self, node, path):
        try:
            value = eval_expr(node, {})
            replacement = Literal(value, LITERAL_TYPES[type(value)], node.line, node.col)
            return self.record("constant_fold", "Constant folded", node, replacement, path)
        except (MiniSQLError, ValueError):
            # Leave failing arithmetic and integers too large to display for runtime.
            return node

    def record(self, rule, action, original, replacement, path):
        before = expr_label(original)
        after = expr_label(replacement)
        self.log.append(f"{action} {before} -> {after}")
        self.steps.append({"rule": rule, "before": before, "after": after, "path": list(path)})
        return replacement
