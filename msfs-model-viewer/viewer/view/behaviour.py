"""Evaluate a small numeric subset of simulator behaviour expressions. No scripting."""
import operator
import re


class Machine:
    def __init__(self, values):
        self.values = values

    def run(self, expression):
        binary = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv,
                  "==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le,
                  ">": operator.gt, ">=": operator.ge, "and": (lambda a, b: bool(a and b)), "or": (lambda a, b: bool(a or b)),
                  "min": min, "max": max}
        stack = []
        for token in re.findall(r"\([^()]*\)|\S+", expression):
            if token.startswith("(") and token.endswith(")"):
                key = token[1:-1].split(",")[0].strip().upper()
                stack.append(self.values[key])
            elif token in binary:
                right = stack.pop()
                stack.append(binary[token](stack.pop(), right))
            elif token in ("!", "not"):
                stack.append(not stack.pop())
            elif token == "abs":
                stack.append(abs(stack.pop()))
            else:
                stack.append(float(token))
        if len(stack) != 1:
            raise ValueError("expected a single result")
        return stack
