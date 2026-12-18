import copy
from .ast_nodes import BinaryOp, UnaryOp, Literal, Star

class Optimizer:
    def __init__(self):
        self.log = []

    def optimize(self, stmt):
        opt = copy.deepcopy(stmt)
        self.log = []

        for item in opt.columns:
            if not isinstance(item.expr, Star):
                item.expr = self.fold_expr(item.expr)

        if opt.where is not None:
            opt.where = self.fold_expr(opt.where)

        for ob in opt.order_by:
            ob.expr = self.fold_expr(ob.expr)

        return opt, self.log

    def fold_expr(self, node):
        if isinstance(node, UnaryOp):
            operand = self.fold_expr(node.operand)
            node.operand = operand
            if isinstance(operand, Literal):
                if node.op == "NOT" and operand.data_type == "BOOL":
                    res = not operand.value
                    self.log.append(f"Constant folded NOT {operand.value} -> {res}")
                    return Literal(res, "BOOL", node.line, node.col)
                if node.op == "-" and operand.data_type in ("INT", "FLOAT"):
                    res = -operand.value
                    self.log.append(f"Constant folded -{operand.value} -> {res}")
                    return Literal(res, operand.data_type, node.line, node.col)
                if node.op == "+" and operand.data_type in ("INT", "FLOAT"):
                    return operand
            return node

        if isinstance(node, BinaryOp):
            left = self.fold_expr(node.left)
            right = self.fold_expr(node.right)
            node.left = left
            node.right = right

            if isinstance(left, Literal) and isinstance(right, Literal):
                if node.op in ("+", "-", "*", "/", "%") and left.data_type in ("INT", "FLOAT") and right.data_type in ("INT", "FLOAT"):
                    if node.op in ("/", "%") and right.value == 0:
                        return node
                    if node.op == "+":
                        res = left.value + right.value
                    elif node.op == "-":
                        res = left.value - right.value
                    elif node.op == "*":
                        res = left.value * right.value
                    elif node.op == "/":
                        res = left.value / right.value
                    elif node.op == "%":
                        res = left.value % right.value
                    dtype = "FLOAT" if isinstance(res, float) else "INT"
                    self.log.append(f"Constant folded {left.value} {node.op} {right.value} -> {res}")
                    return Literal(res, dtype, node.line, node.col)

                if node.op in ("=", "!=", "<", "<=", ">", ">=") and left.data_type != "NULL" and right.data_type != "NULL":
                    if node.op == "=":
                        res = left.value == right.value
                    elif node.op == "!=":
                        res = left.value != right.value
                    elif node.op == "<":
                        res = left.value < right.value
                    elif node.op == "<=":
                        res = left.value <= right.value
                    elif node.op == ">":
                        res = left.value > right.value
                    elif node.op == ">=":
                        res = left.value >= right.value
                    self.log.append(f"Constant folded {left.value} {node.op} {right.value} -> {res}")
                    return Literal(res, "BOOL", node.line, node.col)

            if node.op == "AND":
                if isinstance(left, Literal) and left.data_type == "BOOL":
                    if left.value is False:
                        self.log.append("Simplified FALSE AND expr -> FALSE")
                        return Literal(False, "BOOL", node.line, node.col)
                    if left.value is True:
                        self.log.append("Simplified TRUE AND expr -> expr")
                        return right
                if isinstance(right, Literal) and right.data_type == "BOOL":
                    if right.value is False:
                        self.log.append("Simplified expr AND FALSE -> FALSE")
                        return Literal(False, "BOOL", node.line, node.col)
                    if right.value is True:
                        self.log.append("Simplified expr AND TRUE -> expr")
                        return left

            if node.op == "OR":
                if isinstance(left, Literal) and left.data_type == "BOOL":
                    if left.value is True:
                        self.log.append("Simplified TRUE OR expr -> TRUE")
                        return Literal(True, "BOOL", node.line, node.col)
                    if left.value is False:
                        self.log.append("Simplified FALSE OR expr -> expr")
                        return right
                if isinstance(right, Literal) and right.data_type == "BOOL":
                    if right.value is True:
                        self.log.append("Simplified expr OR TRUE -> TRUE")
                        return Literal(True, "BOOL", node.line, node.col)
                    if right.value is False:
                        self.log.append("Simplified expr OR FALSE -> expr")
                        return left

            return node

        return node
