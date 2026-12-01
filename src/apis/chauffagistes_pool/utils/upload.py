from asyncpg import Pool
from ....utils.converter import from_string_to_number
from init import app, log
from typing import List, Tuple
from chauff_cmn.models import PoolUser, Repartition


async def archive_stats(user_id: str, user: PoolUser, repartition: dict[str, Repartition]):
    """Archive les statistiques des workers dans la base de données."""
    pool: Pool = app["db_pool"]

    # Préparer les données
    records: List[Tuple[str, float, float, float, float, float, float, str]] = []

    for worker in user.worker:
        # Extraction du nom du worker
        worker_name_parts = worker.workername.split(".")
        worker_name = (
            worker_name_parts[1] if len(worker_name_parts) > 1 else "worker sans nom"
        )

        # Récupération du pourcentage de répartition
        worker_repartition = repartition.get(worker.workername)
        percentage = worker_repartition.percentage * 100 if worker_repartition else 0.0

        # Construction du tuple
        records.append(
            (
                worker_name,
                from_string_to_number(worker.hashrate1m),
                from_string_to_number(worker.hashrate5m),
                from_string_to_number(worker.hashrate1hr),
                from_string_to_number(worker.hashrate1d),
                from_string_to_number(worker.hashrate7d),
                percentage,
                user_id,
            )
        )

    if not records:
        log.info(f"Aucun worker à archiver pour l'utilisateur {user_id}")
        return

    try:
        # Utilisation correcte du pool
        async with pool.acquire() as connection, connection.transaction():
            # Utiliser copy_records_to_table avec la connexion acquise
            await connection.copy_records_to_table(
                "worker_stats_raw",
                records = records,
                columns = [
                    "worker_id",
                    "avg_hashrate1m",
                    "avg_hashrate5m",
                    "avg_hashrate1h",
                    "avg_hashrate1d",
                    "avg_hashrate7d",
                    "avg_weight",
                    "user",
                ],
                timeout = 30,  # Timeout optionnel
            )

        log.info(f"Archivé {len(records)} records pour l'utilisateur {user_id}")

    except Exception as e:
        log.exception(f"Erreur lors de l'archivage pour {user_id}: {str(e)}")
        raise
