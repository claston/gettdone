"""Signup mail rendering; commercial data comes from the public catalog at send time."""
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote

from app.application.black_friday import purchase_terms
from app.application.purchase_email_service import safe_url, site_url

TEMPLATES = Path(__file__).resolve().parents[1] / 'email_templates' / 'signup'
logger = logging.getLogger(__name__)


def _template(name, values):
    source = (TEMPLATES / name).read_text(encoding='utf-8')
    return re.sub(r'\{\{\s*(\w+)\s*\}\}', lambda match: values[match[1]], source)


def render_signup_email(kind, *, name, plans, confirmation_url=None, expires_at=None):
    base = site_url()
    values = {'name': escape(name.strip() or 'cliente'), 'site_url': escape(base, quote=True)}
    text = [f'Olá, {name.strip() or "cliente"}!', '', 'Obrigado por se cadastrar no OFX Simples. É um prazer ter você por aqui.']
    if kind == 'confirmation':
        if not safe_url(confirmation_url):
            raise ValueError('Invalid confirmation URL')
        expiry = datetime.fromisoformat(expires_at)
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        label = expiry.astimezone(timezone(timedelta(hours=-3))).strftime('%d/%m/%Y às %Hh%M (horário de Brasília)')
        values.update(confirmation_url=escape(confirmation_url, quote=True), expires_at_label=escape(label))
        text += ['', 'Confirme seu e-mail para liberar sua conta no OFX Simples.',
                 f'Confirme seu e-mail: {confirmation_url}', f'Este link expira em: {label}.']
        subject = 'Confirme seu e-mail no OFX Simples'
    elif kind == 'welcome':
        text += ['', 'Sua conta está pronta. Entre para usar as conversões gratuitas disponíveis.',
                 f'Acessar o conversor: {base}/ofx-convert.html']
        subject = 'Boas-vindas ao OFX Simples! Conte com a gente'
    else:
        raise ValueError('Unknown signup email kind')

    number = os.getenv('WHATSAPP_SUPPORT_NUMBER', '').strip()
    values['support_section'] = ''
    if re.fullmatch(r'[1-9][0-9]{7,14}', number):
        url = f'https://wa.me/{number}?text=' + quote('Olá! Fiz meu cadastro no OFX Simples e gostaria de tirar uma dúvida.')
        display = f'+{number}'
        if number.startswith('55') and len(number) == 13:
            display = f'+55 ({number[2:4]}) {number[4:9]}-{number[9:]}'
        values['support_section'] = _template('support.html', {
            'whatsapp_url': escape(url, quote=True), 'whatsapp_display': escape(display)})
        text += ['', 'Ficou com alguma dúvida? Fale com nossa equipe pelo WhatsApp.', f'{display}: {url}']

    rows, offers = [], []
    for plan in sorted(plans, key=lambda item: int(item.get('price_cents', 0))):
        cents = int(plan.get('price_cents', 0))
        period = plan.get('billing_period')
        if cents <= 0 or plan.get('currency') != 'BRL' or period not in {'monthly', 'prepaid_quarter'}:
            continue
        amount = f'{cents / 100:,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')
        price = f'R$ {amount}' + ('/mês' if period == 'monthly' else ' pelos 3 meses')
        quota = int(plan.get('quota_limit', 0))
        description = f'{quota:,}'.replace(',', '.')
        description += ' páginas por mês' if plan.get('quota_mode') == 'pages' else ' conversões por ciclo'
        if plan.get('team_seats'):
            description += f' · Até {int(plan["team_seats"])} usuários'
        terms = purchase_terms(plan.get('code', ''))
        offers.append(f'{plan["name"]}: {price} — {description}. {terms}'.strip())
        rows.append('<tr><td style="padding:17px 0;border-bottom:1px solid #e4eaf3;">'
                    f'<p style="margin:0 0 5px;font-size:17px;color:#172b4d;font-weight:bold;">{escape(plan["name"])}</p>'
                    f'<p style="margin:0;font-size:14px;line-height:22px;color:#536178;">{escape(description)}</p>'
                    f'<p style="margin:8px 0;font-size:21px;color:#003ec7;font-weight:bold;">{escape(price)}</p>'
                    + (f'<p style="font-size:13px;line-height:21px;color:#64748b;">{escape(terms)}</p>' if terms else '')
                    + '</td></tr>')
    values['plans_section'] = ''
    if rows:
        values['plans_section'] = _template('plans.html', {
            'plan_rows': '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">'
                         + ''.join(rows) + '</table>', 'plans_url': escape(base + '/planos.html', quote=True)})
        text += ['', 'Mais extratos na sua rotina? Conheça os planos pagos. A contratação é opcional.', *offers,
                 f'Confira preços, limites e condições vigentes: {base}/planos.html']
    text += ['', 'Conte com a gente,', 'Equipe OFX Simples']
    if kind == 'confirmation':
        text += ['', 'Se você não solicitou este cadastro, ignore esta mensagem.']
    return {'subject': subject, 'text': '\n'.join(text), 'html': _template(kind + '.html', values)}


def signup_catalog(service):
    try:
        return service.list_public_plans()
    except Exception:
        # Optional offers must never prevent delivery of the confirmation link.
        logger.warning('signup_email_catalog_unavailable', exc_info=True)
        return []


async def deliver_welcome_email(service, mail, user):
    try:
        message = render_signup_email('welcome', name=user.name, plans=signup_catalog(service))
        await mail.send_text_email(to_email=user.email, idempotency_key=f'signup-welcome/{user.user_id}', **message)
    except Exception:
        # Account activation is committed before this optional notification.
        logger.warning('signup_welcome_delivery_failed user_id=%s', user.user_id, exc_info=True)
