# M9

Minimální počítač: MC68B09, 32K RAM, 32K ROM, MC6850. MeshCore v tom není. Postavený je simulátor s cykly, ROM monitor a popis desky, podle kterého se to dá zapojit. Součástky jsem nekupoval a nic jsem nevysílal.

## Otázka

Jak rychle smí jít sériová linka, když v patici opravdu sedí 6850, a jestli obsluha přerušení na taktu 1,8432 MHz stíhá souvislý proud bajtů.

## Odpověď

Nejvyšší běžná rychlost, kterou datasheet ještě dovolí, je 57600 Bd. Krystal 7,3728 MHz dává E = 1,8432 MHz. Polovina z toho, 921,6 kHz, jde na TxClk a RxClk, dělička v ACIA je ÷16. To se vejde do MC68A50 (strop 1,0 MHz) a MC68B50 (1,5 MHz). Holá MC6850 končí na 0,8 MHz, takže na 57600 Bd nestačí. 115200 Bd by chtělo 1,8432 MHz na hodinách ACIA. To je nad 1,5 MHz i u verze B.

Na té legální rychlosti trvá bit 32 cyklů E a rámec 8N1 přesně 320. Obsluha, která bajt uloží, naměřila 120 cyklů včetně těch 18 na vstup do IRQ. Tři sta bajtů bez mezery, procesor přitom nedělá nic než `bra *`: v 6850 se neztratí nic. Ztratí se až bajty, které se nevejdou do kruhu 255 míst. Těch je při třech stech bajtech 45 a počítá je program, ne příznak OVRN.

Když je maska I zavřená, ztratí se už druhý bajt. Z padesáti jich model zahodí 49. Počítadlo v RAM zůstane nula, protože obsluha neběží a OVRN nemá kdo přečíst.

Nejkratší sudý rámec, který tahle obsluha ještě stíhá, má 118 cyklů. To by bylo zhruba 156 kBd. 115200 Bd je rámec 160 cyklů, takže program by ho stihl. Katalog 6850 ho nepustí. Mez není v obsluze.

Čísla jsou v `results/budget.json`. Testy: `python -m unittest tests.test_m9`.

## Co v adresáři je

| Soubor | Obsah |
| --- | --- |
| `m9/rom.asm` | monitor, 745 bajtů od adresy 9000 |
| `m9/cpu.py` | podmnožina 6809, cykly podle tabulky D-1, vstup IRQ 18 cyklů |
| `m9/acia.py` | 6850 včetně dvoukrokového OVRN |
| `m9/asm.py` | assembler té podmnožiny, kterou ROM používá |
| `m9/machine.py` | mapa paměti a krok sběrnice |
| `MACHINE.md` | zapojení pro stůl |
| `docs/index.html` | totéž ve zkratce, otevírá se z disku |

Monitor umí výpis paměti (`D`), počítadlo OVRN (`O`), skok (`G`) a nahrání S-recordu (`L`, končí S9). Návrat z programu je SWI. Vytiskne adresu instrukce za SWI.

## Co nefunguje jako úplný počítač

CPU neumí celou instrukční sadu. Chybí SYNC, CWAI a většina stránky 0x11. ROM na ně nesahá a testy je nevolají. Vstup do IRQ je 18 cyklů podle obrázku 9 v datasheetu, není to číslo z tabulky opcode. FIRQ a NMI nejsou v testech puštěné, jejich vektory vedou na holé RTI.

Simulátor nehlídá analogové časy kromě těch, které jdou spočítat z E a z katalogových stropů kmitočtu a šířky pulsu. Deska fyzicky nestojí.

## Další hodina

Osadit desku podle `MACHINE.md` a změřit na skutečné MC68A50, jestli se 57600 Bd chová jako model: při volné masce I žádné OVRN, při dlouhém úseku se zavřeným I ztráta hned druhého bajtu. Druhá věc, která by simulátor dotáhla, je úplná sada opcode proti veřejnému testu 6809. Na rozhodnutí o 57600 Bd to není potřeba.
