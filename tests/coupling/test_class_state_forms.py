"""Every form of instance-state write ``ClassState`` tells apart."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.coupling.class_state import ClassState

# (statement in a method, writes private state, writes any instance state)
_FORMS = [
    ("setattr(self, '_x', 1)", True, True),
    ("setattr(self, 'x', 1)", False, True),
    ("setattr(self)", False, True),
    ("setattr()", False, False),
    ("setattr(other, '_x', 1)", False, False),
    ("setattr(super(), '_x', 1)", False, False),
    ("getattr(self, '_x')", False, False),
    ("self.__setattr__('_x', 1)", True, True),
    ("self.__setattr__('x', 1)", False, True),
    ("self.__setattr__()", False, True),
    ("super().__setattr__('_x', 1)", True, True),
    ("object.__setattr__(self, '_x', 1)", True, True),
    ("object.__setattr__(self, 'x', 1)", False, True),
    ("object.__setattr__(other, '_x', 1)", False, False),
    ("object.__setattr__()", False, False),
    ("type(self).__setattr__(self, '_x', 1)", True, True),
    ("Base.__setattr__(self, '_x', 1)", False, True),
    ("self.other.__setattr__('_x', 1)", False, False),
    ("self._x.append(1)", True, False),
    ("self._x['k'].append(1)", True, False),
    ("self.x.append(1)", False, False),
    ("self._x.index(1)", False, False),
    ("append(self._x)", False, False),
    ("self.__dict__.update(_x=1)", True, True),
    ("self.__dict__.update(x=1)", False, True),
    ("self.__dict__.update(**kw)", True, True),
    ("self.__dict__.update({'_x': 1})", True, True),
    ("self.__dict__.update({'x': 1})", False, True),
    ("self.__dict__.update(kw)", True, True),
    ("self.__dict__.pop('x')", False, True),
    ("self.__dict__.clear()", False, True),
    ("self.__dict__['_x'].append(1)", True, False),
    ("self.__dict__['_x'] = 1", True, True),
    ("self.__dict__['x'] = 1", False, True),
    ("self.__dict__[key] = 1", False, True),
    ("del self.__dict__['_x']", False, False),
    ("self.__dict__['_x']['k'] = 1", True, False),
    ("self.__dict__ = {}", True, True),
    ("self._x['k'] = 1", True, False),
    ("del self._x['k']", True, False),
    ("return self._x['k']", False, False),
    ("self.x['k'] = 1", False, False),
    ("self._x = 1", True, True),
    ("self.x = 1", False, True),
    ("del self._x", False, False),
    ("other._x = 1", False, False),
]


@pytest.mark.parametrize(("body", "private", "stored"), _FORMS)
def test_write_form(body: str, *, private: bool, stored: bool) -> None:
    node = ast.parse(f"class A:\n    def f(self): {body}\n").body[0]
    assert isinstance(node, ast.ClassDef)
    state = ClassState(node)
    assert (not state.stores_none(), not state.stores_nothing()) == (private, stored)
