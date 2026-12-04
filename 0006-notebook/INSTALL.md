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


debian:

```
apt source alpine
cd alpine-2.26+dfsg
patch -p1 --dry-run -F3 < /path/to/0006-notebook.patch
#patch -p1 -F3 < /path/to/0006-notebook.patch
dpkg-buildpackage -b -us -uc
cd ..
sudo dpkg -i alpine-xxxxxx.deb
```

'gf_o_t -> gf_io_t' may needed in older version of alpine:

```
vi alpine/send.c +1982
```
