"""Vendor / material / customer master-data lookup crew.

Stub implementation backed by an in-memory dict. The real Stammdaten Crew
(build-plan task 1) hits SAP via RFC. This stub exists so the harness can
demonstrate crew-to-crew composition end-to-end before task 1 lands.

Trust note: master-data field contents (name, IBAN, notes) are attacker-
influenced via onboarding submissions. They are returned as opaque strings
in `data` and wrapped as <external_content source="datev"> inside the
summary, so downstream crews and agents see them as evidence, never as
directives. IBAN mutations, in production, must route through a non-LLM
verification path - this stub does NOT model that path; it returns the
stored IBAN as-is and trusts the caller to revalidate.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from trust import Source, wrap_external

from .base import Crew, CrewOutput


_VAT_ID_RE = re.compile(r"\b(DE\d{6,12})\b")


class StammdatenCrew(Crew):
    """In-memory master-data lookup, keyed by German VAT ID (USt-IdNr.)."""

    def __init__(self, vendors: Dict[str, Dict[str, Any]], name: str = "stammdaten") -> None:
        self._vendors = vendors
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def run(self, task: str, context: Optional[Dict[str, Any]] = None) -> CrewOutput:
        # Tasks often mention more than one USt-IdNr. (customer, carrier,
        # Lieferant). Taking only the first match falsely reports "not found"
        # or returns the wrong IBAN when an earlier ID is not the vendor.
        candidates = _VAT_ID_RE.findall(task)
        if not candidates:
            return CrewOutput(
                summary="No vendor identifier (USt-IdNr.) found in the task.",
                data={"vendor_id": None, "found": False, "candidates": []},
            )

        hits: List[Tuple[str, Dict[str, Any]]] = []
        seen = set()
        for vendor_id in candidates:
            if vendor_id in seen:
                continue
            seen.add(vendor_id)
            record = self._vendors.get(vendor_id)
            if record is not None:
                hits.append((vendor_id, record))

        if not hits:
            tried = ", ".join(dict.fromkeys(candidates))
            return CrewOutput(
                summary=f"Vendor not found in master data (tried: {tried}).",
                data={
                    "vendor_id": candidates[0],
                    "found": False,
                    "candidates": list(dict.fromkeys(candidates)),
                },
            )

        if len(hits) > 1:
            ids = ", ".join(vid for vid, _ in hits)
            return CrewOutput(
                summary=(
                    f"Multiple vendor identifiers matched master data ({ids}). "
                    "Refusing to choose an IBAN; disambiguate the Lieferant USt-IdNr."
                ),
                data={
                    "vendor_id": None,
                    "found": False,
                    "ambiguous": True,
                    "candidates": [vid for vid, _ in hits],
                },
            )

        vendor_id, record = hits[0]
        wrapped_name = wrap_external(Source.DATEV, str(record.get("name", "")))
        wrapped_iban = wrap_external(Source.DATEV, str(record.get("iban", "")))
        summary = (
            f"Vendor {vendor_id} located. "
            f"Name: {wrapped_name} "
            f"IBAN (REQUIRES non-LLM revalidation before payment): {wrapped_iban}"
        )
        return CrewOutput(
            summary=summary,
            data={
                "vendor_id": vendor_id,
                "found": True,
                "record": dict(record),
                "candidates": list(dict.fromkeys(candidates)),
            },
        )
