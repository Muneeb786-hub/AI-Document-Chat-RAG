"""The permission every API route needs in accounts mode. Routes missing from this table are refused."""
import re

# READ responses are rechecked while they are sent; MEMBER is for any member's own actions, such as leaving.
PUBLIC, SIGNED_IN, MEMBER, READ, WRITE, MANAGE = 'public', 'signed_in', 'member', 'read', 'write', 'manage'
ROLE_PERMISSIONS = {
    'reader': {MEMBER, READ},
    'editor': {MEMBER, READ, WRITE},
    'admin': {MEMBER, READ, WRITE, MANAGE},
}

ROUTES = {
    ('GET', '/health'): PUBLIC,
    ('GET', '/ready'): PUBLIC,
    ('GET', '/openapi.json'): PUBLIC,
    ('POST', '/auth/sign-in'): PUBLIC,
    ('POST', '/auth/activate'): PUBLIC,
    ('POST', '/auth/reset-password'): PUBLIC,
    ('POST', '/auth/invitation'): PUBLIC,
    ('POST', '/auth/accept-invitation'): PUBLIC,
    ('GET', '/auth/me'): SIGNED_IN,
    ('POST', '/auth/sign-out'): SIGNED_IN,
    ('POST', '/auth/change-password'): SIGNED_IN,
    ('POST', '/auth/join'): SIGNED_IN,
    ('GET', '/session'): READ,
    ('GET', '/documents'): READ,
    ('GET', '/documents/{doc_id}/chunks'): READ,
    ('POST', '/documents/query'): READ,
    ('POST', '/documents/compare'): READ,
    ('POST', '/chat/stream'): READ,
    ('POST', '/chat/query'): READ,
    ('POST', '/chat/extract'): READ,
    ('PUT', '/feedback/{message_id}'): READ,
    ('GET', '/feedback/{message_id}'): READ,
    ('DELETE', '/feedback/{message_id}'): READ,
    # Conversations are private: these only ever reach the person's own.
    ('GET', '/conversations'): READ,
    ('GET', '/conversations/{conversation_id}'): READ,
    ('PATCH', '/conversations/{conversation_id}'): READ,
    ('DELETE', '/conversations/{conversation_id}'): READ,
    ('POST', '/documents/upload'): WRITE,
    ('POST', '/documents/sample'): WRITE,
    ('POST', '/documents/{doc_id}/retry'): WRITE,
    # Editors may delete only their own uploads; DocumentService checks who uploaded the document.
    ('DELETE', '/documents/{doc_id}'): WRITE,
    ('POST', '/workspace/leave'): MEMBER,
    ('PATCH', '/workspace'): MANAGE,
    ('GET', '/workspace/usage'): READ,
    ('GET', '/workspace/billing'): MANAGE,
    ('POST', '/workspace/billing'): MANAGE,
    ('GET', '/workspace/members'): MANAGE,
    ('PATCH', '/workspace/members/{user_id}'): MANAGE,
    ('DELETE', '/workspace/members/{user_id}'): MANAGE,
    ('GET', '/workspace/invitations'): MANAGE,
    ('POST', '/workspace/invitations'): MANAGE,
    ('DELETE', '/workspace/invitations/{invitation_id}'): MANAGE,
}
_PATTERNS = [(method, re.compile(re.sub(r'\{\w+\}', '[^/]+', path)), permission) for (method, path), permission in ROUTES.items()]


def required_permission(method, path):
    """The permission for a path below the API prefix, or None when no route declares it."""
    return next((permission for verb, pattern, permission in _PATTERNS if verb == method and pattern.fullmatch(path)), None)
