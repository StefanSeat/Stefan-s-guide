# Gest efekat za Google Meet

Gde predjes rukom, postajes anime verzija sebe. V znakom ceo ti prelazis u efekat.
Efekat ide **samo na tebe**: AI izdvaja tvoju siluetu, a soba iza tebe ostaje prava
(taster `p` ili opcija `--ceo-kadar` stavlja efekat i na pozadinu).
Slika ide u **OBS Virtual Camera**, koju u Meetu biras kao kameru.

## Instalacija (jednom)

1. Instaliraj **Python 3.10 ili noviji** (na Windowsu stikliraj "Add Python to PATH").
2. Instaliraj **OBS Studio**. Otvori ga, klikni **Start Virtual Camera**, pa ga zatvori.
   (Ovo samo registruje virtuelnu kameru. OBS posle ne mora da bude upaljen.)
3. U ovom folderu pokreni:

```bash
pip install -r requirements.txt
```

## Pokretanje

```bash
python efekat.py
```

Otvorice se prozor za pregled. U Google Meetu: Podesavanja > Video > Kamera > **OBS Virtual Camera**.

Korisne opcije: `--camera 1` (druga kamera), `--width 960 --height 540` (brze na slabijem racunaru),
`--no-virtual` (samo probaj, bez Meeta), `--ceo-kadar` (efekat i na pozadinu).

## Gestovi

| Gest | Sta radi |
|---|---|
| Otvoren dlan, pomeras ga | "Brises" sliku i otkrivas efekat gde je dlan presao |
| Samo kaziprst gore | Precizna cetkica (vrh prsta) |
| V znak, drzi ~1 s | Ceo ti prelazis u efekat (krug se siri iz ruke), ponovo za povratak |
| Pesnica, drzi ~1 s | Brise efekat, vraca te u normalu |
| Palac gore, drzi ~1 s | Sledeci stil |

Zuti krug u pregledu pokazuje koliko jos treba da drzis gest. Tacke na ruci i tekst vidis samo ti, ne idu u Meet.

Tasteri u prozoru: `q` izlaz, `s` stil, `c` obrisi, `f` ceo efekat, `p` samo ja / i pozadina, `h` sakrij oznake, `m` ogledalo.

## Pravi anime izgled (AI model)

Bez modela radi stil "crtani (bez AI)", koji je brz ali je obican filter. Za pravi anime izgled:

1. Na GitHubu nadji projekat **AnimeGANv3** (ili AnimeGANv2) i u njegovim *Releases* skini neki `.onnx` model
   (npr. Hayao, Shinkai ili Portrait sketch varijante).
2. Stavi `.onnx` fajl u folder `models/`.
3. Pokreni ponovo. Model se pojavljuje kao prvi stil, ostale biras palcem gore ili tasterom `s`.

Brzina: sa grafickom karticom (NVIDIA, ili Windows preko DirectML) je glatko. Na samom procesoru AI sloj
kasni par desetinki sekunde za kamerom; smanji `--anime-size 384` ili `256` ako je presporo.
Za NVIDIA ubrzanje: `pip install onnxruntime-gpu`; za bilo koju karticu na Windowsu: `pip install onnxruntime-directml`.

## Potpuna zamena sa AI likom

V znak vec pretvara ceo kadar u odabrani stil. Ako zelis da ti lice postane **neka druga osoba** (deepfake uzivo),
to radi zaseban alat, npr. **Deep-Live-Cam**: ubacis sliku lica, on menja tvoje lice uzivo, a njegov prozor
uhvatis u OBS-u (Window Capture) i pustis kroz OBS Virtual Camera. Treba jaka NVIDIA kartica.
Koristi samo svoje lice ili lice osobe koja je pristala, i reci ljudima na pozivu da je u pitanju efekat.

## Problemi

- **"Virtuelna kamera nije dostupna"**: OBS nije instaliran ili nikad nije pokrenut Start Virtual Camera.
  Na Linuxu treba `v4l2loopback`.
- **Meet ne vidi OBS kameru**: ugasi i upali Meet tab posle pokretanja skripte.
- **Crna slika / pogresna kamera**: probaj `--camera 1`.
- **Ruka se ne prepoznaje**: vise svetla, ruka celom vidljiva u kadru.
- **Efekat "curi" na pozadinu ili ti fali deo tela**: bolje svetlo spreda i pozadina koja nije iste boje kao odeca.
