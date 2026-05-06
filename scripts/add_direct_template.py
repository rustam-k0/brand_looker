import requests

template = {
    "name": "Direct Contact Warning",
    "recipient_type": "direct",
    "variables_schema": {"brand_name": "Name of the brand"},
    "body_template": """
<p>Dear Site Owner,</p>
<p>We are contacting you on behalf of <strong>{brand_name}</strong>
regarding the service operating at <strong>{domains}</strong>.</p>
<p>Our systems have detected that this service may be using intellectual
property or brand assets belonging to {brand_name} without proper authorization.
This may confuse users and create brand impersonation risk.</p>
<p>We kindly request that you promptly remove the infringing content or contact
us immediately to resolve this matter amicably. If no action is taken, we may
escalate this to your hosting provider or registrar.</p>
<p>Sincerely,</p>
<p>Brand Protection Team, {brand_name}</p>
    """
}

r = requests.post("http://localhost:8000/api/templates", json=template)
print(r.status_code, r.text)
