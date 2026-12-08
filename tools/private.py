"""Encrypted bundle of the private sources (book text, translations, grammar, alignment).

pack:   python3 private.py pack   BUILD_DIR OUT_BIN   (password + salt from BUILD_DIR/work/secret.json)
unpack: python3 private.py unpack IN_BIN DEST_DIR PASSWORD SALT_HEX [ITERATIONS]
The salt is the one in the published meta.json, so only the app password is needed to restore.
"""
import sys, os, io, json, tarfile, secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes


def key(pw, salt_hex, it):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=bytes.fromhex(salt_hex), iterations=it).derive(pw.encode())


if sys.argv[1] == 'pack':
    build, out = sys.argv[2], sys.argv[3]
    sec = json.load(open(os.path.join(build, 'work', 'secret.json')))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        t.add(os.path.join(build, 'content'), 'content')
        t.add(os.path.join(build, 'work', 'raw.json'), 'work/raw.json')
        t.add(os.path.join(build, 'work', 'align'), 'work/align')
    iv = secrets.token_bytes(12)
    blob = iv + AESGCM(key(sec['password'], sec['salt'], sec['iterations'])).encrypt(iv, buf.getvalue(), None)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'wb').write(blob)
    print('packed', len(blob), 'bytes')
else:
    src, dest, pw, salt = sys.argv[2:6]
    it = int(sys.argv[6]) if len(sys.argv) > 6 else 600000
    data = open(src, 'rb').read()
    plain = AESGCM(key(pw, salt, it)).decrypt(data[:12], data[12:], None)
    with tarfile.open(fileobj=io.BytesIO(plain), mode='r:gz') as t:
        t.extractall(dest, filter='data')
    print('unpacked into', dest)
