# This file is part of Tryton.  The COPYRIGHT file at the top level of
# this repository contains the full copyright notices and license terms.
import os.path

from genshi.template import MarkupTemplate, TextTemplate
from genshi.template.eval import UndefinedError
from genshi.template.loader import TemplateLoader, TemplateNotFound

from trytond._safe_genshi import SafeIncludeLoader
from trytond.tests.test_tryton import TestCase


class GenshiTestCase(TestCase):

    def test_no_builtins(self):
        "Test no builtins"
        with self.assertRaises(UndefinedError):
            str(TextTemplate("${open('%s').read()}" % __file__).generate())

    def test_no_private_name(self):
        "Test no private name"
        with self.assertRaisesRegex(ValueError, r"invalid name '__import__'"):
            str(TextTemplate("${__import__('os')}").generate())

    def test_no_private_attribute(self):
        "Test no private attribute"
        with self.assertRaisesRegex(
                ValueError, r"invalid attribute '__getattribute__'"):
            str(TextTemplate("${True.__getattribute__}").generate())

    def test_no_import(self):
        "Test no import"
        with self.assertRaisesRegex(ValueError, r"invalid import"):
            str(MarkupTemplate("<?python import os?>").generate())

    def test_no_import_from(self):
        "Test no import from"
        with self.assertRaisesRegex(ValueError, r"invalid import from"):
            str(MarkupTemplate("<?python from os import popen?>").generate())

    def test_no_subscript_access_to_private(self):
        "Test no subscript access to private attribute"
        with self.assertRaises(UndefinedError):
            str(TextTemplate("${True['__getattribute__']}").generate())

    def test_no_subscript_access_to_private_eval(self):
        "Test no subscript access to computed private attribute"
        with self.assertRaises(UndefinedError):
            str(TextTemplate("${True[key]}").generate(key='__getattribute__'))

    def test_no_format_abuse(self):
        "Test abusing str.format() doesn't work"
        with self.assertRaisesRegex(
                ValueError, r"invalid format string '{0.__globals__}'"):
            str(TextTemplate("${'{0.__globals__}'.format(f)}")
                .generate(f=lambda x: x))
        with self.assertRaisesRegex(
                ValueError, r"invalid format string '{h.__globals__}'"):
            str(TextTemplate("${'{h.__globals__}'.format(h=f)}")
                .generate(f=lambda x: x))
        with self.assertRaisesRegex(
                ValueError, r"invalid format string '{0.__globals__}'"):
            str(TextTemplate("${str.format('{0.__globals__}', f)}")
                .generate(f=lambda x: x))

    def test_no_generator_frame_abuse(self):
        "Test no generator frame abuse"
        with self.assertRaisesRegex(
                ValueError, "can not access generator internals"):
            str(TextTemplate("${(y for y in []).gi_frame.f_globals}")
                .generate())

    def test_no_include_absolute_files(self):
        "Test no include of absolute files"
        include_xml = (
            '<p xmlns:xi="http://www.w3.org/2001/XInclude">'
            '<xi:include href="/etc/hostname" parse="text"/>'
            '</p>')
        with self.assertRaises(TemplateNotFound):
            str(MarkupTemplate(include_xml).generate())

    def test_no_include_outside_trytond_files(self):
        "Test no include of files outside of trytond"
        self.assertIs(TemplateLoader, SafeIncludeLoader)

        loader = SafeIncludeLoader([os.path.dirname(__file__)])
        with self.assertRaises(TemplateNotFound):
            loader.load('/etc/hostname')

        with self.assertRaises(TemplateNotFound):
            loader.load(
                '../../../report.mjml', relative_to=os.path.dirname(__file__))
