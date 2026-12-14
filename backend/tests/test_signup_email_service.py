from app.application.signup_email_service import render_signup_email


def test_signup_renders_current_catalog_escapes_fields_and_formats_expiry(monkeypatch):
    monkeypatch.setenv('WHATSAPP_SUPPORT_NUMBER', '5511911808493')
    message = render_signup_email('confirmation', name='<Ana>', confirmation_url='https://example.test/confirm#token=abc',
        expires_at='2026-12-13T22:00:00+00:00', plans=[dict(name='Plano <novo>', price_cents=4590,
        currency='BRL', billing_period='monthly', quota_mode='pages', quota_limit=750, team_seats=3)])
    assert '&lt;Ana&gt;' in message['html'] and '<Ana>' not in message['html']
    assert 'Plano &lt;novo&gt;' in message['html']
    assert 'R$ 45,90' in message['html'] and '750 páginas' in message['html']
    assert '13/12/2026 às 19h' in message['html']
    assert 'https://wa.me/5511911808493' in message['html']
    assert 'Confirme seu e-mail: https://example.test/confirm#token=abc' in message['text']
    assert '{{' not in message['html']


def test_welcome_omits_unconfigured_support_and_empty_catalog(monkeypatch):
    monkeypatch.setenv('WHATSAPP_SUPPORT_NUMBER', 'invalid')
    message = render_signup_email('welcome', name='Ana', plans=[])
    assert 'Sua conta está pronta' in message['html']
    assert 'wa.me' not in message['html']
    assert 'Conhecer os planos' not in message['html']
    assert 'Seu e-mail foi confirmado' not in message['html']
    assert '/ofx-convert.html' in message['html']
    assert 'Confirmar meu e-mail' not in message['html']


def test_signup_preserves_prepaid_terms_and_excludes_free_plans(monkeypatch):
    monkeypatch.delenv('WHATSAPP_SUPPORT_NUMBER', raising=False)
    message = render_signup_email('welcome', name='Ana', plans=[
        dict(code='free', name='Grátis', price_cents=0, currency='BRL', billing_period='monthly'),
        dict(code='black_friday_3_meses', name='Pacote', price_cents=5990, currency='BRL',
             billing_period='prepaid_quarter', quota_mode='pages', quota_limit=1000)])
    assert 'Grátis' not in message['html']
    assert 'R$ 59,90 pelos 3 meses' in message['html']
    assert 'sem renovação automática' in message['html']
    assert 'sem renovação automática' in message['text']
