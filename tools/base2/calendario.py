"""Dias úteis para a liquidação Visa no Brasil: sem sábado, domingo e feriado nacional bancário.

Prazo como no sistema de referência (LAYOUT.md, "Prazo de liquidação"): data base + N dias corridos e, se cair em
dia não útil, o próximo dia útil.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache


def _pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


@lru_cache(maxsize=None)
def feriados(ano: int) -> frozenset[date]:
    """Feriados nacionais em que não há liquidação (calendário bancário)."""
    pascoa = _pascoa(ano)
    fixos = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25)]
    if ano >= 2024:
        fixos.append((11, 20))  # Dia da Consciência Negra (Lei 14.759/2023)
    moveis = [pascoa - timedelta(days=48), pascoa - timedelta(days=47),  # Carnaval (segunda e terça)
              pascoa - timedelta(days=2),                                # Sexta-feira Santa
              pascoa + timedelta(days=60)]                               # Corpus Christi
    return frozenset([date(ano, m, d) for m, d in fixos] + moveis)


def dia_util(d: date) -> bool:
    return d.weekday() < 5 and d not in feriados(d.year)


def proximo_dia_util(d: date) -> date:
    """O próprio dia, se for útil; senão o próximo dia útil."""
    while not dia_util(d):
        d += timedelta(days=1)
    return d


def prazo(base: date, dias_corridos: int) -> date:
    """Data base + dias corridos, empurrada para o próximo dia útil."""
    return proximo_dia_util(base + timedelta(days=dias_corridos))
