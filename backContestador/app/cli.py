import click
import json
from flask import current_app
from flask.cli import with_appcontext

from app.extensions import db
from app.models import User
from app.services.accounts import has_usable_password, set_unusable_password, setup_url
from app.services.address_catalog import import_inegi_address_catalog


@click.command("create-admin")
@click.option("--email", required=True)
@click.option("--password", required=True)
@click.option("--name", default="Admin")
@with_appcontext
def create_admin(email, password, name):
    user = User.query.filter_by(email=email.lower()).first()
    if user:
        user.name = name
        user.is_active = True
        user.set_password(password)
        db.session.commit()
        click.echo(f"Admin actualizado: {email}")
        return

    user = User(name=name, email=email.lower(), is_active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    click.echo(f"Admin creado: {email}")


@click.command("create-platform-admin")
@click.option("--email", required=True)
@click.option("--name", default="Admin")
@with_appcontext
def create_platform_admin(email, name):
    """Create (or reuse) a business-less user and print a password setup link."""
    email = email.strip().lower()
    user = User.query.filter_by(email=email).first()
    if not user:
        user = User(name=name, email=email, is_active=True)
        set_unusable_password(user)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Usuario creado: {email}")
    elif not has_usable_password(user):
        click.echo(f"Usuario existente sin contraseña: {email}")
    else:
        click.echo(f"Usuario existente: {email} (el enlace reemplaza su contraseña al usarse)")
    if email not in current_app.config["PLATFORM_ADMIN_EMAILS"]:
        click.echo("Aviso: agrega este correo a PLATFORM_ADMIN_EMAILS para darle acceso de administrador.")
    with current_app.test_request_context():
        click.echo(setup_url(user))


@click.command("import-inegi-address-catalog")
@click.option("--entity", required=True, help="Clave INEGI de entidad, dos dígitos; Baja California es 02.")
@click.option("--municipality", required=True, help="Clave INEGI municipal, tres dígitos; Mexicali es 002.")
@click.option("--entity-name", default=None)
@click.option("--municipality-name", default=None)
@with_appcontext
def import_address_catalog(entity, municipality, entity_name, municipality_name):
    try:
        result = import_inegi_address_catalog(
            entity_code=entity,
            municipality_code=municipality,
            entity_name=entity_name,
            municipality_name=municipality_name,
        )
    except Exception as exc:
        db.session.rollback()
        raise click.ClickException(f"No se importó el catálogo: {type(exc).__name__}: {exc}") from exc
    click.echo(json.dumps(result, ensure_ascii=False, indent=2))


@click.command("close-stale-calls")
@click.option("--minutes", type=int, default=None, help="Edad mínima en minutos; por defecto VOICE_STALE_CALL_MINUTES (15).")
@with_appcontext
def close_stale_calls_command(minutes):
    """Cierra llamadas que quedaron 'en curso' porque se perdió el puente (deploy, caída)."""
    from app.services.voice_realtime import close_stale_calls

    closed = close_stale_calls(minutes)
    click.echo(f"Llamadas cerradas: {closed}")


# --- Platform billing (admin front) -------------------------------------------------


@click.command("close-month")
@click.option("--month", default=None, help="AAAA-MM; por defecto el mes anterior (hora de Tijuana).")
@with_appcontext
def close_month_command(month):
    """Congela el mes: una factura por negocio con el precio, tipo de cambio y costos vigentes."""
    from app.services.billing import close_month

    try:
        invoices = close_month(month)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Facturas creadas: {len(invoices)}")


@click.command("billing-dunning")
@click.option("--days", type=int, default=None, help="Días de atraso antes de bloquear; por defecto BILLING_DUNNING_DAYS.")
@with_appcontext
def billing_dunning_command(days):
    """Bloquea negocios con factura vencida. No manda mensajes. Correr a diario."""
    from app.services.billing import run_dunning

    blocked = run_dunning(days if days is not None else current_app.config["BILLING_DUNNING_DAYS"])
    click.echo(f"Negocios bloqueados: {len(blocked)}" + "".join(f"\n- {item.name}" for item in blocked))


@click.command("sync-costs")
@click.option("--days", type=int, default=45)
@with_appcontext
def sync_costs_command(days):
    """Trae de Twilio el costo de todas las llamadas que aún no lo tienen (sin límite de 25)."""
    from datetime import datetime, timedelta, timezone

    from app.models import CallLog
    from app.services.billing import sync_twilio_costs

    calls = CallLog.query.filter(
        CallLog.twilio_cost_usd.is_(None),
        CallLog.provider_call_sid.isnot(None),
        CallLog.start_time >= datetime.now(timezone.utc) - timedelta(days=days),
    ).all()
    click.echo(f"Costos actualizados: {sync_twilio_costs(calls, limit=None)} de {len(calls)}")


@click.command("exchange-rate")
@click.option("--month", default=None, help="AAAA-MM; por defecto el mes actual.")
@click.option("--rate", type=float, default=None, help="Tipo de cambio manual. Sin él se usa el FIX de Banxico.")
@with_appcontext
def exchange_rate_command(month, rate):
    """Guarda el tipo de cambio del mes: manual, FIX de Banxico (BANXICO_TOKEN) o BILLING_USD_MXN."""
    from app.services.billing import current_month, fetch_banxico_fix, save_exchange_rate

    month = month or current_month()
    source = "manual"
    if rate is None and current_app.config.get("BANXICO_TOKEN"):
        try:
            rate = fetch_banxico_fix(month, current_app.config["BANXICO_TOKEN"])
            source = "banxico"
        except Exception as exc:
            click.echo(f"Banxico no respondió ({exc}); se usa BILLING_USD_MXN.")
    if rate is None:
        rate, source = current_app.config["BILLING_USD_MXN"], "default"
    row = save_exchange_rate(month, rate, source)
    click.echo(f"{row.month}: {row.usd_mxn} ({row.source})")
