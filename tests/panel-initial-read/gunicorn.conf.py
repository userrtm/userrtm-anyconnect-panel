"""Bound the panel's initial TLS read, leaving the rest of the request alone."""
import ssl

_FIRST_READ_SECONDS = 2.5


class _PanelSocket(ssl.SSLSocket):
    _first_read = True

    def recv(self, buflen=1024, flags=0):
        # The sync worker accepts a blocking socket. With deferred TLS, the
        # first read can include the handshake. Do not alter another deadline.
        original = self.gettimeout()
        if not self._first_read or original is not None or not buflen:
            return super().recv(buflen, flags)
        self._first_read = False
        self.settimeout(_FIRST_READ_SECONDS)
        try:
            return super().recv(buflen, flags)
        except TimeoutError:
            # There is no request or response yet. EOF is normal for the
            # sync parser. Avoid its extra graceful drain on this idle peer.
            self.close()
            return b""
        finally:
            if self.fileno() >= 0:
                self.settimeout(original)


def ssl_context(conf, default_ssl_context_factory):
    context = default_ssl_context_factory()
    if conf.worker_class_str == "sync" and context.sslsocket_class is ssl.SSLSocket:
        context.sslsocket_class = _PanelSocket
    return context
