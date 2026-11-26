"""RPA de coleta externa — o robô de web scraping (Pilar 1).

O que ele faz em uma execução:

1. **Navega** o catálogo do portal do fabricante: baixa o índice, descobre os
   links das fichas técnicas e visita cada uma (não recebe a lista pronta).
2. **Extrai** três blocos de contexto técnico complementar ao dado da placa:
   limites de temperatura (IEC 60085), curva de rendimento nominal
   (IEC 60034-30) e limites operacionais + guia de troubleshooting do fabricante.
3. **Estrutura e valida** cada registro com os modelos Pydantic.
4. **Persiste** no PostgreSQL com a proveniência (fonte, URL, modo, `run_id`).
5. **Exporta** JSON + CSV + manifesto em `data/external/` (evidência da coleta).
6. **Audita** a execução inteira em `execution_logs`.

Robustez: cada fonte roda dentro do seu próprio `try/except`. Uma fonte que
falhe (rede, mudança de layout, dado inválido) é registrada como falha parcial
e **não impede** a coleta das demais — o robô nunca aborta o lote inteiro.
"""

from typing import Any
from uuid import UUID

from digitaltwin.bots import AutomationBot
from digitaltwin.models import BotResult, ScrapeResult, ScrapingMode
from digitaltwin.scraping import exporter
from digitaltwin.scraping.http_client import fetch
from digitaltwin.scraping.parsers import (
    parse_catalog_index,
    parse_catalog_model,
    parse_efficiency_curve,
    parse_thermal_classes,
    parse_troubleshooting,
)
from digitaltwin.scraping.sources import (
    EFFICIENCY_SOURCE,
    THERMAL_SOURCE,
    Category,
    catalog_index_source,
    model_fixture_name,
    troubleshooting_source,
)


class ScrapingBot(AutomationBot):
    """Bot RPA que coleta e estrutura os dados técnicos externos."""

    name = "scraping_bot"

    # ------------------------------------------------------------------ fontes
    def _collect_thermal(self, run_id: UUID) -> ScrapeResult:
        source = THERMAL_SOURCE
        page = fetch(source.url, source.fixture)
        classes = parse_thermal_classes(page.html, page.url)
        self.repo.upsert_thermal_classes(
            classes, source.name, page.url, page.mode, run_id
        )
        return ScrapeResult(
            source=source.name,
            category=source.category.value,
            source_url=page.url,
            mode=page.mode,
            fetched_at=page.fetched_at,
            records=[item.model_dump() for item in classes],
        )

    def _collect_efficiency(self, run_id: UUID) -> ScrapeResult:
        source = EFFICIENCY_SOURCE
        page = fetch(source.url, source.fixture)
        points = parse_efficiency_curve(page.html, page.url)
        self.repo.upsert_efficiency_points(
            points, source.name, page.url, page.mode, run_id
        )
        return ScrapeResult(
            source=source.name,
            category=source.category.value,
            source_url=page.url,
            mode=page.mode,
            fetched_at=page.fetched_at,
            records=[item.model_dump() for item in points],
        )

    def _collect_catalog(self, run_id: UUID, log) -> ScrapeResult:
        """Navega índice → fichas técnicas, uma requisição por modelo."""
        source = catalog_index_source()
        index = fetch(source.url, source.fixture)
        model_urls = parse_catalog_index(index.html, index.url)
        log.info(f"Catálogo: {len(model_urls)} ficha(s) descoberta(s) no índice")

        records: list[dict[str, Any]] = []
        mode = index.mode
        for url in model_urls:
            try:
                page = fetch(url, model_fixture_name(url))
                spec = parse_catalog_model(page.html, page.url)
                self.repo.upsert_catalog_spec(spec, source.name, page.mode, run_id)
                records.append(spec.model_dump())
                if page.mode is ScrapingMode.OFFLINE:
                    mode = ScrapingMode.OFFLINE
                log.info(f"Ficha coletada: {spec.manufacturer} {spec.model}")
            except Exception as exc:
                # Uma ficha ilegível não invalida o catálogo inteiro.
                log.warning(f"Ficha descartada {url}: {type(exc).__name__}: {exc}")

        if not records:
            raise RuntimeError("Nenhuma ficha técnica pôde ser coletada do catálogo")

        return ScrapeResult(
            source=source.name,
            category=source.category.value,
            source_url=index.url,
            mode=mode,
            fetched_at=index.fetched_at,
            records=records,
        )

    def _collect_troubleshooting(self, run_id: UUID) -> ScrapeResult:
        source = troubleshooting_source()
        page = fetch(source.url, source.fixture)
        entries = parse_troubleshooting(page.html, page.url)
        self.repo.upsert_troubleshooting(
            entries, source.name, page.url, page.mode, run_id
        )
        return ScrapeResult(
            source=source.name,
            category=source.category.value,
            source_url=page.url,
            mode=page.mode,
            fetched_at=page.fetched_at,
            records=[item.model_dump() for item in entries],
        )

    # -------------------------------------------------------------- execute
    def execute(self, run_id: UUID, log: Any) -> BotResult:
        collectors = [
            (THERMAL_SOURCE.name, Category.THERMAL_CLASS,
             lambda: self._collect_thermal(run_id)),
            (EFFICIENCY_SOURCE.name, Category.EFFICIENCY,
             lambda: self._collect_efficiency(run_id)),
            (catalog_index_source().name, Category.CATALOG,
             lambda: self._collect_catalog(run_id, log)),
            (troubleshooting_source().name, Category.TROUBLESHOOTING,
             lambda: self._collect_troubleshooting(run_id)),
        ]
        log.info(f"[{self.name}] {len(collectors)} fonte(s) a coletar")

        results: list[ScrapeResult] = []
        failed_sources: list[str] = []
        outcome = BotResult(records_in=len(collectors))

        for name, category, collect in collectors:
            try:
                result = collect()
                results.append(result)
                log.info(f"Fonte OK: {name} ({category.value}) — "
                         f"{result.count} registro(s), modo={result.mode.value}")
            except Exception as exc:
                failed_sources.append(name)
                outcome.last_error = f"{name}: {type(exc).__name__}: {exc}"
                log.warning(f"Fonte falhou: {outcome.last_error}")

        # Evidência em arquivo (JSON + CSV + manifesto), mesmo em coleta parcial.
        exported: list[str] = []
        for result in results:
            try:
                exported.extend(path.name for path in exporter.export_result(result))
            except OSError as exc:
                log.warning(f"Falha ao exportar {result.source}: {exc}")
        try:
            exporter.write_manifest(str(run_id), results)
        except OSError as exc:
            log.warning(f"Falha ao gravar o manifesto: {exc}")

        outcome.records_ok = len(results)
        outcome.records_failed = len(failed_sources)
        outcome.metadata = {
            "total_records": sum(result.count for result in results),
            "sources_ok": [r.source for r in results],
            "sources_failed": failed_sources,
            "offline_sources": [r.source for r in results if r.mode is ScrapingMode.OFFLINE],
            "files": exported,
        }
        return outcome
