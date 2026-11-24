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
