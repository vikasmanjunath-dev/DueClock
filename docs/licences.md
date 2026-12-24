# Dependency licences

Direct server dependencies (`requirements-server.txt`), read 2026-12-24 from the metadata of the versions installed on the development machine. Several are older than the declared range, so recheck against the shipped image. Indirect dependencies are not listed. The buyer and owner pages load no third-party code, fonts or images.

| Package | Version read | Licence | Source |
| --- | --- | --- | --- |
| fastapi | 0.115.0 | MIT | https://github.com/fastapi/fastapi |
| starlette | 0.38.6 | BSD-3-Clause | https://github.com/encode/starlette |
| uvicorn | 0.30.6 | BSD-3-Clause | https://github.com/encode/uvicorn |
| pydantic | 2.12.5 | MIT | https://github.com/pydantic/pydantic |
| httpx | 0.27.2 | BSD-3-Clause | https://github.com/encode/httpx |
| psycopg2-binary | 2.9.12 | LGPL with exceptions | https://psycopg.org/ |
| requests | 2.32.5 | Apache-2.0 | https://requests.readthedocs.io |
| python-multipart | 0.0.34 | Apache-2.0 | https://github.com/Kludex/python-multipart |
| segno | 1.6.6 | BSD | https://github.com/heuer/segno |
| cryptography | 44.0.2 | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography |
| pypdf | 6.19.0 | BSD-3-Clause | https://github.com/py-pdf/pypdf |

All are permissive except `psycopg2-binary`, which is LGPL with exceptions: it is installed from the package index and imported unmodified.
