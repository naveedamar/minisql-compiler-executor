import operator

from .ast_nodes import BinaryOp, Identifier, Literal, UnaryOp
from .errors import MiniSQLError


BINARY_OPERATIONS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.truediv,
    "%": operator.mod,
    "=": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}
# Keep intermediate integers within the standard JSON decimal conversion limit.
MAX_INTEGER_BITS = 14_000


def eval_expr(node, row):
    if isinstance(node, Literal):
        return node.value
    if isinstance(node, Identifier):
        return row[node.name]
    if isinstance(node, UnaryOp):
        value = eval_expr(node.operand, row)
        if value is None:
            return None
        if node.op == "NOT":
            return not value
        return -value if node.op == "-" else value
    if isinstance(node, BinaryOp):
        return eval_binary(node, row)
    raise TypeError(f"Unsupported expression: {type(node).__name__}")


def eval_binary(node, row):
    left = eval_expr(node.left, row)
    if (node.op == "AND" and left is False) or (node.op == "OR" and left is True):
        return left

    right = eval_expr(node.right, row)
    if node.op == "AND":
        if right is False:
            return False
        return None if left is None or right is None else True
    if node.op == "OR":
        if right is True:
            return True
        return None if left is None or right is None else False

    if left is None or right is None or (node.op in ("/", "%") and right == 0):
        return None
    try:
        result = BINARY_OPERATIONS[node.op](left, right)
        if type(result) is int and result.bit_length() > MAX_INTEGER_BITS:
            raise OverflowError
        return result
    except ArithmeticError as err:
        raise MiniSQLError(
            "Runtime", f"Numeric result is out of range for '{node.op}'", node.line, node.col
        ) from err


def expr_label(node):
    if isinstance(node, Identifier):
        return node.name
    if isinstance(node, Literal):
        return repr(node.value)
    if isinstance(node, UnaryOp):
        return f"{node.op} {expr_label(node.operand)}"
    if isinstance(node, BinaryOp):
        return f"({expr_label(node.left)} {node.op} {expr_label(node.right)})"
    raise TypeError(f"Unsupported expression: {type(node).__name__}")
