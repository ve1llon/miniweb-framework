"""Регистрация и поиск обработчиков. Маршруты добавляются до старта сервера."""

from collections.abc import Callable
from urllib.parse import unquote

from .contracts import Handler, HTTPError

Pattern = tuple[str | None, ...]
Names = tuple[str, ...]


def _parse_template(path: str) -> tuple[Pattern, Names]:
    """Заменяем параметры на None, чтобы /<id> и /<name> имели общий ключ."""
    if not path.startswith("/") or "?" in path or "#" in path:
        raise ValueError(f"Неверный шаблон пути {path!r}")

    pattern = []
    names = []
    for part in path[1:].split("/"):
        if "<" not in part and ">" not in part:
            pattern.append(part)
            continue

        name = part[1:-1]
        if not (part.startswith("<") and part.endswith(">") and name.isidentifier()):
            raise ValueError(f"Неверный параметр {part!r}")
        if name in names:
            raise ValueError(f"Параметр {name!r} повторяется")
        names.append(name)
        pattern.append(None)
    return tuple(pattern), tuple(names)


def _matches(pattern: Pattern, parts: tuple[str, ...]) -> bool:
    if len(pattern) != len(parts):
        return False
    for expected, value in zip(pattern, parts):
        if expected is None:
            if not value:
                return False
        elif expected != value:
            return False
    return True


class PathRouter:
    def __init__(self):
        # Шаблон -> метод -> (функция, имена параметров в порядке сегментов).
        self._routes: dict[Pattern, dict[str, tuple[Handler, Names]]] = {}

    def route(self, method: str, pattern: str) -> Callable[[Handler], Handler]:
        """Декоратор регистрирует функцию при объявлении и сохраняет её имя."""
        method = method.upper()
        if not method or not method.isalpha() or not method.isascii():
            raise ValueError(f"Неверный метод {method!r}")
        key, names = _parse_template(pattern)

        def register(handler: Handler) -> Handler:
            methods = self._routes.setdefault(key, {})
            if method in methods:
                raise ValueError(f"Маршрут уже зарегистрирован для {method} {pattern}")
            methods[method] = (handler, names)
            return handler

        return register

    def resolve(self, method: str, path: str) -> tuple[Handler, dict[str, str]]:
        """Возвращает функцию и параметры либо сообщает о 404 или 405."""
        path = path.partition("?")[0]
        if not path.startswith("/"):
            raise HTTPError(404, "Route not found")
        parts = tuple(unquote(part) for part in path[1:].split("/"))

        # Сначала выбираем путь. В первом различающемся сегменте
        # буквальное совпадение имеет приоритет перед параметром.
        best = None
        best_priority = ()
        for pattern in self._routes:
            if not _matches(pattern, parts):
                continue
            priority = tuple(segment is not None for segment in pattern)
            if best is None or priority > best_priority:
                best = pattern
                best_priority = priority

        if best is None:
            raise HTTPError(404, "Route not found")

        methods = self._routes[best]
        method = method.upper()
        if method not in methods:
            allow = ", ".join(sorted(methods))
            raise HTTPError(405, "Method not allowed", {"Allow": allow})

        handler, names = methods[method]
        values = (value for segment, value in zip(best, parts) if segment is None)
        return handler, dict(zip(names, values))
