# Using your own mail server

Tryggare can hand its mail to a server on the same machine or network. Add it in
Django admin under **Mail providers** (Mailleverantörer), with the provider type
"Mail server (SMTP)".

| Field | Value |
|---|---|
| Server | The machine's address on the network, such as `192.168.1.10` |
| Encryption and port | None and 25, STARTTLS and 587, or TLS from the start and 465 |
| Check the server's certificate | Off if you made the certificate yourself |
| Username, password | Empty if the server needs no login |

Fill in "Send a test to" and save. If the test fails, the page says why.

To try everything else before anyone gets mail, turn on **Test mode** (Testläge)
in the admin and list your own address. It applies to every provider. All other
mail is captured, and is not sent later when test mode is turned off.

- **Not `localhost`:** Tryggare runs in a container, where `localhost` is the
  container. If the mail server is a container too, put both on a shared network
  and use its service name.
- **The server must listen on the network and accept Tryggare as a sender.** In
  Postfix, that is `inet_interfaces`, and `mynetworks` with the address mail from
  the container arrives from. Never open it to everyone: an open relay is soon
  used for spam.
- **Delivery is up to that server.** Mail sent straight from a home connection
  often ends up as spam or is refused. The sender's domain needs SPF and DKIM for
  the server, or the server can pass mail on to a provider.
- **Mailouts** also need "Allows bulk mail". If the server passes mail on to a
  provider, it is that provider's terms that count. Tryggare cannot see them.
