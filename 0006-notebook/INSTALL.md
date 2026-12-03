with homebrew:

```
  brew install openssl@3
  cd ~/alpine-note/alpine

  ./configure \
    --prefix="$(brew --prefix)" \
    --with-ssl-dir="$(brew --prefix openssl@3)" \
    --with-ssl-certs-dir="$(brew --prefix)/etc/openssl@3" \
    --without-ldap --without-krb5

  make -j1 c-client
  make -j6

  ./alpine/alpine -conf | grep '^notebook-folder='
  python3 ../alpine-patches/0006-notebook/notebook-smoke.py ./alpine/alpine
```
