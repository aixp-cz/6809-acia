# Deník

## Rozhodnutí

Zadání po třech odmítnutých námětech: minimální počítač MC6809, 32K RAM, 32K ROM, MC6850 ACIA. MeshCore, TinyGS ani LoRa v tom nejsou.

Otázka, kterou ten stroj umí rozhodnout: jak rychle smí jít sériová linka, když je v pouzdře opravdu 6850 a ne moderní UART, a jestli obsluha přerušení na tomhle taktu stíhá souvislý proud bytů.

## Hodiny

Z tabulky sériového taktu v manuálu Osborne 1, která cituje Motorolu, je strop kmitočtu TxClk/RxClk v režimu ÷16 a ÷64:

- MC6850: 0,8 MHz
- MC68A50: 1,0 MHz
- MC68B50: 1,5 MHz

115200 Bd při ÷16 chce na pinech ACIA 1,8432 MHz. To je nad 1,5 MHz i u MC68B50. Nejvyšší běžná rychlost, která se vejde do MC68A50, je 57600 Bd: hodiny 921,6 kHz, dělička ÷16.

CPU je MC68B09. Krystal 7,3728 MHz, vnitřní dělička ÷4, E = 1,8432 MHz (perioda 542 ns, mez 68B09 je 500 ns). Hodiny ACIA jsou E dělené dvěma v 74HC74.

Na tomhle páru vychází bit přesně na 32 cyklů E a rámec 8N1 na 320 cyklů E. Model ACIA ten počet používá.

## Přerušení

Podle programovacího manuálu M6809PM, oddíl 3.4: IRQ uloží celý stav, v uloženém CC je E, a nastaví jen masku I. F nechává. FIRQ ukládá jen PC a CC a nastaví I i F. SWI nastaví I i F.

Obrázek 9 v datasheetu MC6809 kreslí po posledním cyklu instrukce 18 cyklů skládání a čtení vektoru, než přijde opcode obsluhy. Tolik cyklů si počítá i tenhle model. Není to číslo vytištěné jako „21“ v tabulce opcode.

## Model přeplnění 6850

Datasheet: příznak OVRN se ve stavovém registru objeví až ve chvíli, kdy se přečte předchozí platný znak, a do té doby zůstává RDRF. Nový znak se ztratí, starý zůstane. Čtení dat, které už OVRN ukázalo, příznaky smaže. Master reset je zápis CR1=CR0=1, tedy hodnota 0x03, a pouzdro nemá vývod reset.

## Decode

64K nestačí na 32K RAM, 32K ROM a ještě ACIA vedle. Pouzdra jsou plná. Díra je stránka 8000–8FFF: tam je ACIA (zrcadlená), ROM i RAM mlčí. Použitelná ROM v CPU je 9000–FFFF, 28 KiB. V obrazu pro programátor EPROM ty adresy pořád jsou, CPU je nevidí.

## Co naměřil simulátor

Obsluha IRQ, která bajt uloží do kruhu, trvá 120 cyklů E včetně vstupu do přerušení a RTI. Zahazování při plném kruhu trvá 95 cyklů. Rámec na 57600 Bd má 320 cyklů.

Tři sta bajtů nalitých bez mezery, zatímco procesor jen skáče `bra *` a maska I je volná: hardware OVRN zůstane 0, v kruhu zůstane 255 bajtů a 45 se zahodí v programu. Se maskou I v jedničce se z 50 bajtů ztratí 49 už v 6850 a počítadlo v RAM zůstane 0, protože obsluha vůbec neběží.

Nejkratší sudá délka rámce, při které se těch 40 bajtů ještě neztratí, je 118 cyklů E. To by byla linka asi 156 kBd. 115200 Bd je rámec 160 cyklů, takže tahle obsluha by ho časově stihla. Pouzdro 6850 takový kmitočet na TxClk/RxClk nedovolí ani ve verzi B. Mez je katalog, ne program.
