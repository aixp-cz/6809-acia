# M9 — MC68B09, 32K RAM, 32K ROM, MC6850

Stroj, který se dá poskládat na stole. Program v ROM a měření času obsluhy jsou v simulátoru v adresáři `m9/`. Tady je zapojení, podle kterého simulátor počítá.

## Co je na stole

| Součást | Úloha |
| --- | --- |
| MC68B09 | CPU. Krystal 7,3728 MHz, vnitřní dělička ÷4, E = 1,8432 MHz. Mez 68B09 je 2 MHz. |
| 62256 | RAM 32K na 0000–7FFF. |
| 28C256 | EPROM/EEPROM 32K. CPU z ní vidí 9000–FFFF. |
| MC68A50 nebo MC68B50 | Sériový obvod. Obyčejná MC6850 na tuhle rychlost nestačí. |
| 74HC74 | Z E udělá 921,6 kHz pro TxClk a RxClk. |
| 74HC04, 74HC32, 74HC10, 74HC4075 | Invertor, OR, trojvstupý NAND, trojvstupý OR. |
| USB-UART 5 V | Tx Data z 6850 je 5 V. Adaptér musí 5 V na svém vstupu snést. ±12 V z RS-232 sem nepatří. |

Napájení celé desky je 5 V.

## Hodiny

Krystal je paralelní, mezi EXTAL a XTAL, podle obrázku oscilátoru v datasheetu MC6809. Kondenzátory sem neopisuji, berou se z katalogu konkrétního krystalu.

E = 7,3728 MHz / 4 = 1,8432 MHz. Jedna polovina 74HC74 je dělička ÷2: hodiny jsou E, vstup D je spojený s výstupem /Q, oba asynchronní set/reset (/PRE, /CLR) jsou na +5 V. Výstup Q má 921,6 kHz a jde na TxClk i RxClk. Druhá polovina obvodu nesmí mít vstupy ve vzduchu: hodiny a D na zem, /PRE a /CLR na +5 V.

Řídicí registr ACIA se po master resetu (zápis 0x03) nastaví na 0x95: přerušení od přijímače, RTS v nule, 8N1, dělička ÷16.

921,6 kHz × 1/16 = 57600 Bd. Rámec 8N1 má 10 bitů, takže bit trvá 32 cyklů E a celý rámec 320 cyklů E.

Strop kmitočtu TxClk/RxClk v režimu ÷16 je u MC6850 0,8 MHz, u MC68A50 1,0 MHz a u MC68B50 1,5 MHz (tabulka, kterou přetiskuje technický manuál Osborne 1 podle Motoroly). 921,6 kHz se vejde do A50 a B50, ne do holé 6850. 115200 Bd by chtělo na pinech 1,8432 MHz, a to je nad 1,5 MHz i u MC68B50.

Minimální šířka pulsu hodin v režimu ÷16 je v datasheetu MC6850 600 ns, u A50 450 ns a u B50 280 ns. Polovina periody 921,6 kHz je 542 ns. I podle šířky pulsu tedy A50 a B50 ano, holá 6850 ne.

## Vývody, které musí mít úroveň, jinak CPU nejede

MC6809, ne varianta E. MRDY v jedničce nechává E a Q běžet, v nule je natahuje. DMA/BREQ v nule žádá o sběrnici. /HALT v nule zastaví procesor. /NMI, /FIRQ a /IRQ jsou aktivní v nule.

| Signál | Kam |
| --- | --- |
| MRDY, DMA/BREQ, /HALT, /NMI, /FIRQ | pull-up 4k7 na +5 V |
| /RESET | pull-up 4k7, tlačítko proti zemi |
| /IRQ | pull-up 4k7 a zároveň vývod /IRQ z 6850 |

6850 má /IRQ s otevřeným kolektorem a bez vnitřního pull-upu. Datasheet 6809 uvádí, že po resetu je NMI zablokované, dokud se poprvé nezapíše ukazatel zásobníku. ROM to dělá první instrukcí.

/CTS a /DCD u 6850 jsou aktivní v nule. Pro USB-UART se oba spojí se zemí. Jednička na /DCD vypne přijímač a může držet přerušení.

## Výběr obvodu

A15 = 0 je RAM. A15 = 1 a aspoň jeden z A14, A13, A12 je ROM. A15 = 1 a A14 = A13 = A12 = 0 je stránka 8000–8FFF, na které leží ACIA. RS je A0, registr status/control je sudá adresa, data lichá, a v té stránce se to zrcadlí. Zápis do ROM se neprovede: /WE u 28C256 je na +5 V.

NOT_HOLE je trojvstupý OR: A14 OR A13 OR A12 (74HC4075).

| Signál | Vzorec |
| --- | --- |
| RAM /CS | A15 OR /E (74HC32, /E z 74HC04) |
| RAM /OE | negace R/W |
| RAM /WE | R/W (u 6809 je při zápisu v nule) |
| ROM /CE | trojvstupý NAND z A15, E a NOT_HOLE (74HC10) |
| ROM /OE | negace R/W |
| ROM /WE | +5 V |
| ACIA E | E procesoru |
| ACIA CS0 | +5 V |
| ACIA CS1 | A15 |
| ACIA /CS2 | NOT_HOLE |
| ACIA RS | A0 |
| ACIA R/W | R/W procesoru |

RAM a ROM jsou vybrané jen po dobu jedničky na E, takže se neperou o sběrnici, dokud procesor data nepustí. ACIA má vlastní vstup E, proto se její výběry E-em znovu nehrají.

## Mapa

| Adresy | Co tam je |
| --- | --- |
| 0000–00FF | přímá stránka, proměnné monitoru |
| 0300–03FF | kruh přijatých bajtů |
| 1000– | rozumné místo pro program nahraný po sériové lince |
| 7E00 | vrchol zásobníku |
| 8000–8FFF | ACIA, čtení i zápis |
| 9000–FFEF | monitor, 745 bajtů od 9000 |
| FFF0–FFFF | vektory |

Čtení adresy 8000 přečte stav ACIA a může smazat příznak. Výpis paměti přes tuhle stránku proto není nevinný.

## Monitor

Po startu vytiskne `M9` a výzvu `* `. Příjem jde přerušením IRQ do kruhu. Vysílání čeká na TDRE. V kruhu je 255 míst; když je plný, bajt se zahodí v programu a hardware ACIA o tom neví. Příkaz `O` tiskne čtyři hexadecimální číslice počítadla, které zvyšuje obsluha, když v 6850 uvidí OVRN.

| Příkaz | Účinek |
| --- | --- |
| D ssss eeee | hexadecimální výpis, včetně koncové adresy, 16 bajtů na řádek |
| O | počítadlo OVRN, jak ho viděla obsluha |
| G aaaa | skok na adresu |
| L | další řádky jsou S-recordy, S1 ukládá, S9 končí |

Program spuštěný přes G se vrací instrukcí SWI. Monitor vytiskne `SWI` a adresu, která zůstala v zásobníku, tedy adresu instrukce za SWI. Špatný kontrolní součet S1 se ohlásí otazníkem a zapsané bajty se smažou.

Obsluha IRQ nepoužívá přímou stránku. Index B,X je znaménkový, proto se index do kruhu skládá v D a přičítá jako D,X, což je bez znaménka.
