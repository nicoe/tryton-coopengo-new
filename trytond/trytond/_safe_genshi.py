# This file is part of Tryton.  The COPYRIGHT file at the top level of
# this repository contains the full copyright notices and license terms.
import ast
import os.path
import re

from genshi.template.astutil import ASTTransformer
from genshi.template.eval import (
    BUILTINS, Code, ExpressionASTTransformer, TemplateASTTransformer)
from genshi.template.loader import TemplateLoader, TemplateNotFound


_root_path = os.path.dirname(__file__)


class SafeIncludeLoader(TemplateLoader):

    def load(self, filename, relative_to=None, cls=None, encoding=None):
        if os.path.isabs(filename):
            raise TemplateNotFound(filename, self.search_path)
        elif relative_to:
            filename = os.path.join(os.path.dirname(relative_to), filename)
            filename = os.path.normpath(filename)
            if os.path.isabs(filename):
                raise TemplateNotFound(filename, self.search_path)
            for path in self.search_path:
                if not isinstance(path, str):
                    raise TemplateNotFound(filename, self.search_path)
                p = os.path.join(path, filename)
                p = os.path.normpath(p)
                if not p.startswith(os.path.join(_root_path, '')):
                    raise TemplateNotFound(filename, self.search_path)
        return super().load(filename, relative_to, cls, encoding)


class _SafeASTTransformer(ASTTransformer):

    def visit_Attribute(self, node):
        if (node.attr.startswith('_')
                and node.attr not in {'__class__', '__name__'}):
            raise ValueError(f"invalid attribute {node.attr!r}")
        if isinstance(node.value, ast.GeneratorExp):
            raise ValueError("can not access generator internals")
        return super().visit_Attribute(node)

    def visit_Import(self, node):
        raise ValueError("invalid import")

    def visit_ImportFrom(self, node):
        raise ValueError("invalid import from")

    def visit_Name(self, node):
        if (node.id.startswith('_')
                and not node.id.startswith('__relatorio_')
                and node.id not in {'_'}):
            raise ValueError(f"invalid name {node.id!r}")
        return super().visit_Name(node)

    def visit_Call(self, node):
        to_check = None
        if isinstance(node.func, ast.Attribute) and node.func.attr == 'format':
            match node.func.value:
                case ast.Constant(value=v):
                    # ''.format(*args, **kwargs)
                    to_check = v
                case ast.Name(id='str'):
                    # str.format(a_string, *args, **kwargs)
                    if node.args:
                        to_check = node.args[0].value
        if to_check and re.search(r'\.__', to_check):
            raise ValueError(f"invalid format string {to_check!r}")
        return super().visit_Call(node)


class SafeExpressionASTTransformer(
        _SafeASTTransformer, ExpressionASTTransformer):
    pass


class SafeTemplateASTTransformer(_SafeASTTransformer, TemplateASTTransformer):
    pass


ALLOWED_BUILTINS = {
    'False',
    'True',
    'None',
    'abs',
    'all',
    'any',
    'ascii',
    'bin',
    'bool',
    'bytearray',
    'bytes',
    'chr',
    'complex',
    'dict',
    'dir',
    'divmod',
    'enumerate',
    'filter',
    'float',
    'format',
    'frozenset',
    'hasattr',
    'hash',
    'hex',
    'int',
    'iter',
    'len',
    'list',
    'map',
    'max',
    'min',
    'next',
    'oct',
    'ord',
    'pow',
    'range',
    'repr',
    'reversed',
    'round',
    'set',
    'slice',
    'sorted',
    'str',
    'sum',
    'tuple',
    'zip',
    }


def genshi_patch():
    import genshi.template.eval
    import genshi.template.loader

    code__init__ = Code.__init__

    def patched_code__init__(
            self, source, filename=None, lineno=-1, lookup='strict',
            xform=None):
        if self.mode == 'eval':
            xform = SafeExpressionASTTransformer
        else:
            xform = SafeTemplateASTTransformer
        code__init__(
            self, source, filename=filename, lineno=lineno, lookup=lookup,
            xform=xform)
    Code.__init__ = patched_code__init__

    @classmethod
    def patched_lookup_item(cls, obj, key):
        if len(key) == 1:
            key = key[0]
        try:
            return obj[key]
        except AttributeError, KeyError, IndexError, TypeError:
            if isinstance(key, str):
                return cls.undefined(key, owner=obj)
            raise

    genshi.template.loader.TemplateLoader = SafeIncludeLoader
    genshi.template.eval.LookupBase.lookup_item = patched_lookup_item

    for name in BUILTINS.keys() - ALLOWED_BUILTINS:
        BUILTINS.pop(name)
