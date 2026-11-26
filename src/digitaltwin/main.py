"""CLI única da plataforma Digital Twin (versão final — Sprint 4).

Uso: python -m digitaltwin.main <comando> [argumentos]

  Operação
    init                      aplica as migrations pendentes
    run                       orquestrador: agenda todas as RPAs (modo serviço)
    once <bot>                roda uma RPA uma vez. Bots: api, sensor, file,
                              manual, nameplate, association, scraping, events,
                              maintenance, report
    cycle                     roda um ciclo completo do pipeline, em ordem

  Demonstração
    seed                      cadastro (via RPAs) + 7 dias de histórico + contexto
    fault <TAG> <modo>        injeta falha progressiva no simulador de sensores
                              modos: sobreaquecimento | rolamento | sobrecarga |
                                     subtensao | anomalia_sutil
    clear <TAG>               encerra a falha injetada no simulador
    anomaly [TAG] [perfil]    (sem simulador) grava leituras anômalas direto na
                              camada silver; perfis: critico | alerta
    normalize [TAG]           (sem simulador) grava leituras normais

  Evidências e resultados
    benchmark                 avalia o detector em cenários rotulados (sem banco)
    report                    gera o relatório da frota (HTML + JSON)
    evidence                  exporta as evidências de execução em evidencias/
"""

import json
import sys

from digitaltwin.db import apply_migrations
from digitaltwin.logger import get_logger

log = get_logger("main")


def _print(result) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__)
        return 1
    command, *rest = args

    if command == "benchmark":            # não precisa de banco
        from digitaltwin.intelligence.evaluation import main as benchmark_main

        benchmark_main()
        return 0

    if command == "fault" and len(rest) >= 2:
        from digitaltwin.tools.faults import inject_fault

        _print(inject_fault(rest[0], rest[1]))
        return 0
    if command == "clear" and rest:
        from digitaltwin.tools.faults import clear_fault

        _print(clear_fault(rest[0]))
        return 0

    apply_migrations()

    if command == "init":
        log.info("Schema pronto.")
    elif command == "run":
        from digitaltwin.orchestrator import run_forever

        run_forever()
    elif command == "once" and rest:
        from digitaltwin.orchestrator import build_bots, safe_run

        bots = build_bots()
        if rest[0] not in bots:
            log.error(f"Bot desconhecido: {rest[0]}. Disponíveis: {list(bots)}")
            return 2
        _print(safe_run(bots[rest[0]]))
    elif command == "cycle":
        from digitaltwin.orchestrator import build_bots, run_pipeline

        _print(run_pipeline(build_bots()))
    elif command == "seed":
        from digitaltwin.tools.seed_demo import seed

        seed()
    elif command == "anomaly":
        from digitaltwin.tools.inject_anomaly import inject

        inject(rest[0] if rest else None, rest[1] if len(rest) > 1 else "critico")
    elif command == "normalize":
        from digitaltwin.tools.inject_anomaly import normalize

        normalize(rest[0] if rest else None)
    elif command == "report":
        from digitaltwin.reporting.fleet_report import ReportBot

        _print(ReportBot().run())
    elif command == "evidence":
        from digitaltwin.tools.export_evidence import export_all

        print(export_all())
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
