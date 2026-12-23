# This file is part of Tryton.  The COPYRIGHT file at the top level of
# this repository contains the full copyright notices and license terms.
import ast
import sys

from genshi.template.astutil import ASTTransformer
from genshi.template.eval import (
    BUILTINS, Code, ExpressionASTTransformer, TemplateASTTransformer)
from genshi.template.loader import TemplateLoader, TemplateNotFound

FORBIDDEN_INTERNALS = frozenset((
        # generator attributes
        'gi_frame',
        'gi_code',
        'gi_yieldfrom',
        # coroutine attributes
        'cr_frame',
        'cr_code',
        'cr_await',
        # async generator attributes
        'ag_frame',
        'ag_code',
        'ag_await',
        # frame attributes
        'f_back',
        'f_builtins',
        'f_code',
        'f_globals',
        'f_locals',
        # traceback attributes
        'tb_frame',
        'tb_next',
        # format syntax language is not safe
        'format',
        'format_map',
        # mro allows access to object / type
        'mro',
        ))


class ForbiddenPathError(TemplateNotFound):

    def __init__(self, name, search_path):
        super().__init__(name, search_path)
        self.msg = f'Access to {name!r} is forbidden'


class SafeIncludeLoader(TemplateLoader):

    def load(self, filename, relative_to=None, cls=None, encoding=None):
        if relative_to is None:
            # relative_to is None when the template is loaded from a string
            raise ForbiddenPathError(filename, self.search_path)
        return super().load(filename, relative_to, cls, encoding)


class _SafeASTTransformer(ASTTransformer):

    def _forbidden_name(self, name):
        return (name in FORBIDDEN_INTERNALS
            or (name.startswith('_')
                and name not in {'__name__', '__url__', '__href__'}))

    def visit_Attribute(self, node):
        if self._forbidden_name(node.attr):
            raise ValueError(f"forbidden attribute {node.attr!r}")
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
        if (isinstance(node.func, ast.Attribute)
                and node.func.attr in {'format', 'format_map', 'mro'}):
            raise ValueError(f"forbidden call to {node.func.attr!r}")
        return super().visit_Call(node)

    def visit_MatchClass(self, node):
        if any(self._forbidden_name(attr) for attr in node.kwd_attrs):
            raise ValueError(f"forbidden match case {node!r}")
        return super().visit_MatchClass(node)

    def visit_GeneratorExp(self, node):
        gens = []
        for generator in node.generators:
            # comprehension = (expr target, expr iter, expr* ifs)
            self.locals.append(set())
            gen_kw = {}
            if "is_async" in ast.comprehension._fields:
                gen_kw["is_async"] = False
            iter_ = self.visit(generator.iter)
            gen = ast.comprehension(
                self.visit(generator.target),
                iter_,
                [self.visit(if_) for if_ in generator.ifs],
                **gen_kw)
            gens.append(gen)

        # use node.__class__ to make it reusable as ListComp
        ret = node.__class__(self.visit(node.elt), gens)

        # delete inserted locals
        del self.locals[-len(node.generators):]
        return ret

    visit_ListComp = visit_GeneratorExp

    def visit_Lambda(self, node):
        new_defaults = []
        if ((args := getattr(node, 'args', None))
                and (defaults := getattr(args, 'defaults', None))):
            for default in defaults:
                new_defaults.append(self.visit(default))
        new_kw_defaults = []
        if (args and (kw_defaults := getattr(args, 'kw_defaults', None))):
            for default in kw_defaults:
                new_kw_defaults.append(self.visit(default))

        self.locals.append(self._extract_names(node.args))
        try:
            return ast.Lambda(
                ast.arguments(
                    self.visit(tuple(node.args.posonlyargs)),
                    self.visit(tuple(node.args.args)),
                    self.visit(node.args.vararg),
                    self.visit(tuple(node.args.kwonlyargs)),
                    new_kw_defaults or node.args.kw_defaults,
                    self.visit(node.args.kwarg),
                    new_defaults or node.args.defaults),
                self.visit(node.body))
        finally:
            self.locals.pop()

    def visit_FunctionDef(self, node):
        new_defaults = []
        if ((args := getattr(node, 'args', None))
                and (defaults := getattr(args, 'defaults', None))):
            for default in defaults:
                new_defaults.append(self.visit(default))
        new_kw_defaults = []
        if (args and (kw_defaults := getattr(args, 'kw_defaults', None))):
            for default in kw_defaults:
                new_kw_defaults.append(self.visit(default))

        self.locals.append(self._extract_names(node.args))
        try:
            if sys.version_info >= (3, 12):
                type_params = (None, node.type_params)
            else:
                type_params = (None,)

            return ast.FunctionDef(
                node.name,
                ast.arguments(
                    self.visit(tuple(node.args.posonlyargs)),
                    self.visit(tuple(node.args.args)),
                    self.visit(node.args.vararg),
                    self.visit(tuple(node.args.kwonlyargs)),
                    new_kw_defaults or node.args.kw_defaults,
                    self.visit(node.args.kwarg),
                    new_defaults or node.args.defaults),
                self.visit(tuple(node.body)),
                self.visit(tuple(node.decorator_list)),
                node.returns,
                *type_params)
        finally:
            self.locals.pop()

    def visit_Assign(self, node):
        value = self.visit(node.value)
        targets = self.visit(node.targets)
        return ast.Assign(targets, value)

    def visit_With(self, node):
        new_items = []
        for item in node.items:
            context = self.visit(item.context_expr)
            match item.optional_vars:
                case ast.Name:
                    new_vars = self.visit(node.optional_vars)
                case ast.Tuple | ast.List:
                    new_vars = []
                    for var in node.optional_vars.elts:
                        new_vars.append(self.visit(var))
            new_items.append(ast.withitem(context, new_vars))
        return ast.With(new_items, self.visit(tuple(node.body)))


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
        except (AttributeError, KeyError, IndexError, TypeError):
            if isinstance(key, str):
                return cls.undefined(key, owner=obj)
            raise

    genshi.template.eval.LookupBase.lookup_item = patched_lookup_item
    genshi.template.loader.TemplateLoader = SafeIncludeLoader

    for name in BUILTINS.keys() - ALLOWED_BUILTINS:
        BUILTINS.pop(name)
