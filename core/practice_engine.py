"""Curated Python practice tasks and conservative solution validation.

Exercise statements and hidden tests are maintained separately from the LLM
prompt. The model receives only the task contract; the test harness stays local.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PythonExercise:
    exercise_id: str
    title: str
    prompt: str
    function_name: str
    test_code: str

    @property
    def criteria_total(self) -> int:
        tree = ast.parse(self.test_code)
        return sum(1 for node in ast.walk(tree) if isinstance(node, ast.Assert))


PYTHON_EXERCISES: tuple[PythonExercise, ...] = (
    PythonExercise(
        exercise_id="py_sum_even_numbers_v1",
        title="Lyginių skaičių suma",
        prompt=(
            "Sukurk funkciją `sum_even_numbers(numbers)`. Ji turi priimti sveikųjų "
            "skaičių sąrašą ir grąžinti visų lyginių skaičių sumą. Jei sąrašas tuščias, "
            "grąžink 0. Turi būti teisingai apdorojami ir neigiami skaičiai. "
            "Parašyk tik vieną funkciją su nurodytu pavadinimu."
        ),
        function_name="sum_even_numbers",
        test_code=(
            "candidate = solution.get('sum_even_numbers')\n"
            "assert callable(candidate), 'Funkcija sum_even_numbers turi būti apibrėžta.'\n"
            "assert candidate([1, 2, 3, 4]) == 6, 'Turi susumuoti tik lyginius skaičius.'\n"
            "assert candidate([-4, -3, 0, 5]) == -4, 'Turi teisingai apdoroti neigiamus ir nulį.'\n"
            "assert candidate([]) == 0, 'Tuščiam sąrašui turi grąžinti 0.'\n"
            "print('PRAĖJO: 4/4 patikrinimai')\n"
        ),
    ),
    PythonExercise(
        exercise_id="py_filter_even_numbers_v1",
        title="Lyginių skaičių filtravimas",
        prompt=(
            "Sukurk funkciją `filter_even_numbers(numbers)`. Ji turi grąžinti naują "
            "sąrašą, kuriame palikti tik lyginiai pradinio sąrašo skaičiai, išsaugant "
            "jų pradinę tvarką. Tuščiam sąrašui grąžink tuščią sąrašą. "
            "Parašyk tik vieną funkciją su nurodytu pavadinimu."
        ),
        function_name="filter_even_numbers",
        test_code=(
            "candidate = solution.get('filter_even_numbers')\n"
            "assert callable(candidate), 'Funkcija filter_even_numbers turi būti apibrėžta.'\n"
            "assert candidate([1, 2, 3, 4]) == [2, 4], 'Turi palikti tik lyginius skaičius.'\n"
            "assert candidate([-2, -1, 0, 3]) == [-2, 0], 'Turi išsaugoti neigiamus lyginius skaičius ir nulį.'\n"
            "assert candidate([]) == [], 'Tuščiam sąrašui turi grąžinti tuščią sąrašą.'\n"
            "print('PRAĖJO: 4/4 patikrinimai')\n"
        ),
    ),
    PythonExercise(
        exercise_id="py_longest_word_v1",
        title="Ilgiausio žodžio paieška",
        prompt=(
            "Sukurk funkciją `longest_word(words)`. Ji turi grąžinti ilgiausią "
            "pateikto žodžių sąrašo elementą. Jei du ar daugiau žodžių yra vienodo "
            "ilgio, grąžink pirmą iš jų. Jei sąrašas tuščias, grąžink tuščią eilutę. "
            "Svarbu: prieš pasiekdama pirmą elementą (pavyzdžiui, words[0]), "
            "patikrink, ar sąrašas nėra tuščias. Tuščio sąrašo atveju grąžink ''. "
            "Parašyk tik vieną funkciją su nurodytu pavadinimu."
        ),
        function_name="longest_word",
        test_code=(
            "candidate = solution.get('longest_word')\n"
            "assert callable(candidate), 'Funkcija longest_word turi būti apibrėžta.'\n"
            "assert candidate(['katė', 'dramblys', 'šuo']) == 'dramblys', 'Turi grąžinti ilgiausią žodį.'\n"
            "assert candidate(['abc', 'xyz', 'a']) == 'abc', 'Vienodo ilgio atveju turi grąžinti pirmą žodį.'\n"
            "assert candidate([]) == '', 'Tuščiam sąrašui turi grąžinti tuščią eilutę; prieš words[0] patikrink, ar sąrašas nėra tuščias.'\n"
            "print('PRAĖJO: 4/4 patikrinimai')\n"
        ),
    ),
)


_SAFE_NODE_TYPES = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.Expr,
    ast.If,
    ast.For,
    ast.While,
    ast.Assign,
    ast.AugAssign,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.UnaryOp,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.Is,
    ast.IsNot,
    ast.Call,
    ast.Attribute,
    ast.keyword,
    ast.List,
    ast.Tuple,
    ast.ListComp,
    ast.GeneratorExp,
    ast.comprehension,
    ast.IfExp,
    ast.Subscript,
    ast.Slice,
)

_ALLOWED_CALLS = {
    "len", "range", "sum", "min", "max", "abs", "sorted", "enumerate",
    "zip", "all", "any", "bool", "int", "float", "str", "list", "tuple",
    "set",
}


def validate_python_solution(source: str, required_function: str) -> ast.Module:
    """Allow one simple function and controlled append() on a fresh local list."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Modelis nepateikė Python funkcijos kodo.")
    if len(source.encode("utf-8")) > 32 * 1024:
        raise ValueError("Sugeneruotas sprendimas viršija 32 KB limitą.")

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError(f"Sugeneruotame Python kode yra sintaksės klaida: {exc}") from exc

    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("Sprendime turi būti tik viena funkcija, be papildomų komandų.")

    function = tree.body[0]
    if function.name != required_function:
        raise ValueError(
            f"Funkcijos pavadinimas turi būti {required_function!r}, "
            f"o gautas {function.name!r}."
        )
    if function.decorator_list or function.returns or function.type_comment:
        raise ValueError("Dekoratoriai ir anotacijos šioje praktikos aplinkoje neleidžiami.")
    if function.args.vararg or function.args.kwarg or function.args.kwonlyargs or function.args.defaults:
        raise ValueError("Naudok tik paprastus privalomus funkcijos parametrus.")
    if not function.body:
        raise ValueError("Funkcijos turinys negali būti tuščias.")

    # `list.append()` is a common, safe beginner pattern for building a new list.
    # It is permitted only on a local variable initialized directly as `name = []`.
    empty_list_assignments = set()
    local_list_names = set()
    for node in ast.walk(function):
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.List)
            and not node.value.elts
        ):
            empty_list_assignments.add(id(node))
            local_list_names.add(node.targets[0].id)

    # Build parent links so append() is accepted only as its own statement,
    # never as an expression whose return value is used.
    parents = {
        child: parent
        for parent in ast.walk(tree)
        for child in ast.iter_child_nodes(parent)
    }

    for node in ast.walk(tree):
        if not isinstance(node, _SAFE_NODE_TYPES):
            raise ValueError(
                f"Šiame praktikos etape neleidžiama Python konstrukcija: "
                f"{type(node).__name__}. Naudok paprastą funkciją, sąlygas ir ciklus."
            )

        if isinstance(node, ast.Expr):
            # Python represents a function docstring as Expr(Constant(str)).
            is_function_docstring = (
                bool(function.body)
                and node is function.body[0]
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            )
            call = node.value if isinstance(node.value, ast.Call) else None
            is_safe_append_statement = (
                call is not None
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "append"
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id in local_list_names
                and len(call.args) == 1
                and not call.keywords
            )
            if not (is_function_docstring or is_safe_append_statement):
                raise ValueError(
                    "Atskiros išraiškos neleidžiamos. Leidžiamas tik pradinis docstring "
                    "arba append() kvietimas naujam funkcijos viduje sukurtam sąrašui."
                )

        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise ValueError("Dvigubo pabraukimo specialieji vardai neleidžiami.")

        if isinstance(node, ast.Assign):
            # Do not let a whitelisted list variable be reassigned to another object.
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in local_list_names:
                    if id(node) not in empty_list_assignments:
                        raise ValueError("Sąrašo kaupimo kintamojo negalima priskirti kitam objektui.")

        if isinstance(node, ast.Attribute):
            is_list_append_target = (
                node.attr == "append"
                and isinstance(node.value, ast.Name)
                and node.value.id in local_list_names
                and isinstance(parents.get(node), ast.Call)
                and parents[node].func is node
                and isinstance(parents.get(parents[node]), ast.Expr)
                and parents[parents[node]].value is parents[node]
            )
            if not is_list_append_target:
                raise ValueError("Leidžiamas tik append() metodas naujam vietiniam sąrašui.")

        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id not in _ALLOWED_CALLS and node.func.id != required_function:
                    raise ValueError(f"Funkcijos iškvietimas {node.func.id!r} šiame etape neleidžiamas.")
            elif isinstance(node.func, ast.Attribute):
                allowed_append = (
                    node.func.attr == "append"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in local_list_names
                    and len(node.args) == 1
                    and not node.keywords
                    and isinstance(parents.get(node), ast.Expr)
                    and parents[node].value is node
                )
                if not allowed_append:
                    raise ValueError("Leidžiamas tik append() metodas naujam vietiniam sąrašui.")
            else:
                raise ValueError("Leidžiami tik išvardyti paprastų funkcijų iškvietimai.")
            if node.keywords:
                raise ValueError("Pavadintieji argumentai šiame etape neleidžiami.")

    return tree


def extract_python_solution(model_response: str) -> str:
    """Extract exactly one Python fenced block, or accept a plain code-only response."""
    if not isinstance(model_response, str) or not model_response.strip():
        raise ValueError("Modelis nepateikė sprendimo.")
    blocks = re.findall(
        r"```(?:python|py)\s*\r?\n(.*?)```",
        model_response,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if len(blocks) > 1:
        raise ValueError("Modelis pateikė daugiau nei vieną Python kodo bloką.")
    if blocks:
        return blocks[0].strip()
    return model_response.strip()


def get_python_exercise(exercise_id: str) -> PythonExercise | None:
    return next((item for item in PYTHON_EXERCISES if item.exercise_id == exercise_id), None)


def next_python_exercise(completed_ids: set[str]) -> PythonExercise | None:
    for exercise in PYTHON_EXERCISES:
        if exercise.exercise_id not in completed_ids:
            return exercise
    return None
