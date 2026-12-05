<p align="center">
  <img src="custom_components/sunintegrator/brand/icon.png" width="128" alt="SunIntegrator">
</p>

<h1 align="center">SunIntegrator dla Home Assistant</h1>

<p align="center">
  Integracja do odczytu danych o falownikach fotowoltaicznych, mierniku energii i bilansie z pliku <code>public.json</code> bramki SunIntegrator, w sieci lokalnej, bez chmury.
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=arni077r&repository=ha-sunintegrator&category=integration">
    <img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Dodaj repozytorium do HACS">
  </a>
</p>

> Projekt nieoficjalny, niezwiązany z producentem bramki ani z producentami falowników.

## Dlaczego ta integracja

Standardowy sensor REST zgłasza błędy za każdym razem, gdy plik jest chwilowo niedostępny. Ta integracja działa inaczej:

- odpytuje plik w tle (domyślnie co 30 s, timeout 10 s),
- przy nieudanym odczycie **zachowuje ostatnie znane wartości** i nie zaśmieca logów (wpis tylko na poziomie `debug`),
- encje przechodzą w `unavailable` dopiero po określonej liczbie nieudanych prób z rzędu (domyślnie 10),
- cała konfiguracja jest z poziomu interfejsu, bez YAML-a.

## Co potrafi

- **Falowniki** – każdy falownik z `rs485.emetersread` to osobne urządzenie. Nowy falownik dopisany do pliku dostaje encje automatycznie.
- **Miernik energii** (np. DTSU666) – moc, napięcia, prądy, energia pobrana i oddana.
- **Podsumowania bramki** (sekcja `sum`) – zapotrzebowanie, autokonsumpcja, import i eksport, także z ostatnich 60 minut.
- **Obliczana produkcja dzienna** – opcja dla falowników, które nie podają własnego licznika dziennego (stale pokazują 0).
- Źródłem może być **adres URL** albo **plik lokalny** (np. udział sieciowy zamontowany w systemie).

Integracja była testowana z danymi z falowników Sofar 8.8KTLX-G3 i GoodWe GW50 oraz miernikiem DTSU666. Powinna działać z innymi urządzeniami podłączonymi do tej samej bramki, o ile plik ma ten sam format.

## Wymagania

- Home Assistant **2024.12** lub nowszy
- Dostęp do `public.json` z bramki z poziomu Home Assistanta

## Instalacja

### HACS (zalecana)

1. Kliknij przycisk **Dodaj repozytorium do HACS** powyżej, albo w HACS wybierz menu → *Własne repozytoria* i dodaj `https://github.com/arni077r/ha-sunintegrator` jako kategorię *Integracja*.
2. Pobierz **SunIntegrator** i zrestartuj Home Assistanta.

### Ręcznie

1. Skopiuj katalog `custom_components/sunintegrator` do `/config/custom_components/`.
2. Zrestartuj Home Assistanta.

## Konfiguracja

1. **Ustawienia → Urządzenia i usługi → Dodaj integrację → SunIntegrator**.
2. Podaj źródło danych:
   - adres URL, np. `http://192.168.0.114/public.json`, albo
   - ścieżkę do pliku, np. `/config/www/public.json`.
3. Ustaw odświeżanie (sekundy) i liczbę nieudanych odczytów, po której encje mają stać się niedostępne.

Przy ścieżce do pliku Home Assistant musi mieć dozwolony dostęp do katalogu. Dodaj go w `configuration.yaml` i zrestartuj:

```yaml
homeassistant:
  allowlist_external_dirs:
    - /config/www
```

### Opcje

W **Konfiguruj** przy integracji możesz zmienić źródło, odświeżanie i próg niedostępności, a także wskazać falowniki z obliczaną produkcją dzienną.

## Encje

### Falownik

| Encja | Opis |
|---|---|
| Moc AC | bieżąca moc, W |
| Energia dzisiaj | licznik dzienny z falownika, kWh |
| Energia całkowita | licznik całkowity, kWh |
| Napięcie / Prąd L1–L3 | po stronie AC |
| Moc / Napięcie / Prąd DC1–DC2 | po stronie paneli |
| Temperatura, Współczynnik mocy | |
| Status | wartość podawana przez bramkę (np. `OK`) |
| Czas pracy, Błędy, Ostatni odczyt | diagnostyczne |
| Energia dzisiaj (obliczona) | tylko po włączeniu opcji, patrz niżej |

### Miernik energii

Moc całkowita, pobierana i oddawana, moc na fazach, napięcia i prądy L1–L3, **Energia pobrana**, **Energia oddana**, status, błędy i ostatni odczyt. Moc bierna na fazach i suma energii są domyślnie wyłączone.

### Bramka (sekcja `sum`)

Zapotrzebowanie i Autokonsumpcja (moc i energia) oraz wartości z ostatnich 60 minut: Import z sieci, Eksport do sieci, Autokonsumpcja z PV i Zapotrzebowanie. Wartości „60 min” odświeżają się najprawdopodobniej raz na godzinę. Ich moc i licznik są domyślnie wyłączone.

## Obliczana produkcja dzienna

Niektóre falowniki zwracają dzienny licznik energii zawsze równy `0`. Dla takiego falownika zaznacz go w opcjach integracji w polu **Falowniki z obliczaną produkcją dzienną**. Powstanie encja **Energia dzisiaj (obliczona)**.

- Produkcja dzienna to różnica między bieżącym stanem licznika całkowitego a jego stanem z końca poprzedniego dnia.
- O północy (wg strefy czasowej Home Assistanta) licznik dzienny zeruje się, a wynik poprzedniego dnia trafia do atrybutów `poprzedni_dzien` i `poprzedni_dzien_kwh`.
- Stan jest zapisywany na dysku, więc restart nic nie gubi.
- Liczenie startuje od momentu włączenia opcji. Od następnej północy dane są już pełne.

## Panel Energia

- **Sieć:** pobór → *Energia pobrana*, zwrot → *Energia oddana* (z miernika).
- **Produkcja słoneczna:** dodaj *Energia całkowita* każdego falownika.

## Dobre do wiedzy

- Gdy falowniki wyłączają się po zmroku, bramka podaje ostatnie znane wartości, a status i kody błędów mogą się zmienić (np. `-1`). To zachowanie bramki. Czas ostatniego udanego odczytu pokazuje encja **Ostatni odczyt**.
- Wartości statusu i błędów są przekazywane tak, jak podaje je bramka, bez tłumaczenia kodów.

## Rozwiązywanie problemów

Logi debugowania włączysz w `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.sunintegrator: debug
```

Zgłaszając błąd, nie publikuj w całości pliku `public.json` ani logów z numerami seryjnymi i adresem IP. Zamaż te dane.

Problemy zgłaszaj w [Issues](https://github.com/arni077r/ha-sunintegrator/issues).
