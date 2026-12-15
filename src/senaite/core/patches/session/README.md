# Plone Session Patches

This package contains patches for `plone.session`.

## Session Plugin

The module `plugin` contains patches for the class
`plone.session.plugins.session.SessionPlugin`, the PAS plugin that issues and
validates the `__ac` authentication cookie.

### Patches

The following methods are patched:

- `authenticateCredentials`

### Reason

The plugin validates the ticket but never renews it, so its `timeout` is an
**absolute** lifetime counted from login: the user is logged off that many
seconds after signing in, however busy they are. `authenticateCredentials`
says as much, and leaves the renewal undone:

```python
# XXX Should refresh the ticket if after timeout refresh.
```

The only renewal `plone.session` ships is a beacon, a
`<link rel="stylesheet" href=".../acl_users/session/refresh?...">` in the
`<head>` of every page, registered by the `plone.session:default` profile.
SENAITE never applies that profile, and `main_template` renders no Plone
head links anyway, so on SENAITE nothing refreshes the ticket at all and
`refresh_interval` is read by nobody.

The effect on a laboratory is that "Automatic log-off" does the opposite of
what it offers. A 15 minute setting does not log a user off after 15 idle
minutes: it logs *everybody* off a quarter of an hour after they signed in,
in the middle of entering results, and the work in the form is lost.

The patch renews the ticket from the request that carries it, once it is
halfway through its lifetime, which is what the `# XXX` describes and what
`refresh_interval` was always meant to drive. The setting then means what it
says: log off after this much time **without activity**.

See https://github.com/senaite/senaite.core/pull/3118 for details.

### Notes

Renewing re-signs the cookie and writes a response header. It touches nothing
in the database, so it adds no write and cannot raise a conflict.

A ticket is renewed after `min(refresh_interval, timeout // 2)` seconds, so
an instance whose `refresh_interval` was never brought below its `timeout`
(the plugin's default is 1h, longer than most log-off settings) is covered
without having to re-save anything. Setting `refresh_interval` to a negative
value disables the renewal and restores the absolute lifetime.
