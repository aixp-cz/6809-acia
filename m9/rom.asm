; Monitor M9. Příjem z MC6850 jde přerušením IRQ do kruhu 256 bajtů.
; Odesílání čeká na TDRE. Uživatelský program se vrací instrukcí SWI.

aciast:   equ $8000
aciadt:   equ $8001
stack:    equ $7e00
rxbuf:    equ $0300
rhead:    equ $80
rtail:    equ $81
ovrn:     equ $82
soft:     equ $84
linelen:  equ $86
irqtmp:   equ $87
irqtmp2:  equ $88
hexcnt:   equ $89
hexacc:   equ $8a
hexlo:    equ $8b
addr1:    equ $8c
addr1lo:  equ $8d
addr2:    equ $8e
line:     equ $a0
hbtmp:    equ $d0
slen:     equ $d1
csum:     equ $d2
slen0:    equ $d3
swipc:    equ $d4

          org $9000

reset:
          lds #stack
          clrb
          tfr b,dp
          clr rhead
          clr rtail
          clra
          clrb
          std ovrn
          std soft
          clr linelen
          lda #$03
          sta aciast
          lda #$95
          sta aciast
          andcc #$ef
          ldx #bantxt
          jsr puts

prompt_go:
          clr linelen
          ldx #prtxt
          jsr puts

main:
          jsr read_line
          tst linelen
          beq prompt_go
          ldx #line
          lda ,x+
          cmpa #'D'
          beq cmd_d
          cmpa #'O'
          beq cmd_o
          cmpa #'G'
          beq cmd_g
          cmpa #'L'
          beq cmd_l
          jmp bad

cmd_d:
          jsr skipsp
          jsr hexin
          tst hexcnt
          lbeq bad
          std addr1
          jsr skipsp
          jsr hexin
          tst hexcnt
          lbeq bad
          std addr2
          ldx addr1
dloop:
          cmpx addr2
          lbhi prompt_go
          tfr x,d
          jsr phex4
          lda #':'
          jsr putc
          lda #$20
          jsr putc
          clrb
dbyte:
          cmpx addr2
          bhi dnl
          lda ,x+
          jsr phex2
          lda #$20
          jsr putc
          incb
          cmpb #16
          blo dbyte
dnl:
          jsr crlf
          bra dloop

cmd_o:
          ldd ovrn
          jsr phex4
          jsr crlf
          jmp prompt_go

cmd_g:
          jsr skipsp
          jsr hexin
          tst hexcnt
          lbeq bad
          tfr d,x
          jmp ,x

cmd_l:
load_next:
          jsr read_line
          tst linelen
          beq load_next
          ldx #line
          lda ,x+
          cmpa #'S'
          lbne bad
          lda ,x+
          cmpa #'9'
          lbeq prompt_go
          cmpa #'0'
          beq load_next
          cmpa #'5'
          beq load_next
          cmpa #'1'
          lbne bad
          jsr s1
          lbcs bad
          bra load_next

bad:
          lda #'?'
          jsr putc
          jsr crlf
          jmp prompt_go

read_line:
          clr linelen
rl:
          jsr getc
          cmpa #$0d
          beq rl_cr
          cmpa #$0a
          beq rl
          cmpa #$08
          beq rl_bs
          cmpa #$7f
          beq rl_bs
          cmpa #'a'
          blo rl_ok
          cmpa #'z'
          bhi rl_ok
          suba #$20
rl_ok:
          ldb linelen
          cmpb #72
          bhs rl_echo
          ldx #line
          sta b,x
          inc linelen
rl_echo:
          jsr putc
          bra rl
rl_bs:
          tst linelen
          beq rl
          dec linelen
          lda #$08
          jsr putc
          lda #$20
          jsr putc
          lda #$08
          jsr putc
          bra rl
rl_cr:
          ldb linelen
          ldx #line
          clr b,x
          jsr crlf
          rts

getc:
          pshs b
getc_w:
          lda rhead
          cmpa rtail
          beq getc_w
          orcc #$10
          lda rhead
          cmpa rtail
          beq getc_race
          ldb rhead
          clra
          ldx #rxbuf
          leax d,x
          lda ,x
          incb
          stb rhead
          andcc #$ef
          puls b,pc
getc_race:
          andcc #$ef
          bra getc_w

putc:
          pshs a
putc_w:
          lda aciast
          bita #$02
          beq putc_w
          puls a
          sta aciadt
          rts

puts:
          lda ,x+
          beq puts_done
          jsr putc
          bra puts
puts_done:
          rts

crlf:
          lda #$0d
          jsr putc
          lda #$0a
          jsr putc
          rts

phex4:
          pshs b
          jsr phex2
          puls a
phex2:
          pshs a
          lsra
          lsra
          lsra
          lsra
          jsr phex1
          puls a
          anda #$0f
phex1:
          adda #'0'
          cmpa #'9'
          bls phex_out
          adda #7
phex_out:
          jmp putc

skipsp:
          lda ,x
          cmpa #$20
          bne skip_done
          leax 1,x
          bra skipsp
skip_done:
          rts

hexin:
          clra
          clrb
          std hexacc
          clr hexcnt
hx:
          lda ,x
          jsr nibble
          bcs hx_done
          lsl hexlo
          rol hexacc
          lsl hexlo
          rol hexacc
          lsl hexlo
          rol hexacc
          lsl hexlo
          rol hexacc
          ora hexlo
          sta hexlo
          inc hexcnt
          leax 1,x
          bra hx
hx_done:
          ldd hexacc
          rts

nibble:
          cmpa #'0'
          blo nb_bad
          cmpa #'9'
          bls nb_dig
          cmpa #'A'
          blo nb_bad
          cmpa #'F'
          bhi nb_bad
          suba #7
nb_dig:
          suba #'0'
          andcc #$fe
          rts
nb_bad:
          orcc #$01
          rts

hexbyte:
          lda ,x+
          jsr nibble
          bcs hb_bad
          lsla
          lsla
          lsla
          lsla
          sta hbtmp
          lda ,x+
          jsr nibble
          bcs hb_bad
          ora hbtmp
          andcc #$fe
          rts
hb_bad:
          orcc #$01
          rts

s1:
          clr slen0
          jsr hexbyte
          bcs s1bad
          sta slen
          sta csum
          jsr hexbyte
          bcs s1bad
          sta addr1
          adda csum
          sta csum
          jsr hexbyte
          bcs s1bad
          sta addr1lo
          adda csum
          sta csum
          lda slen
          suba #3
          sta slen
          sta slen0
          ldy addr1
s1loop:
          tst slen
          beq s1ck
          jsr hexbyte
          bcs s1bad
          sta ,y+
          adda csum
          sta csum
          dec slen
          bra s1loop
s1ck:
          jsr hexbyte
          bcs s1bad
          adda csum
          cmpa #$ff
          bne s1bad
          andcc #$fe
          rts
s1bad:
          ldy addr1
s1wipe:
          tst slen0
          beq s1fail
          clr ,y+
          dec slen0
          bra s1wipe
s1fail:
          orcc #$01
          rts

iret:
          rti

; Obsluha nesmí záviset na DP: přímé adresy jsou vynuceně extended.
irqsvc:
          lda >aciast
          bita #$01
          bne irq_have
          rti
irq_have:
          lda >aciadt
          sta >irqtmp
          lda >aciast
          bita #$20
          beq irq_keep
          ldx >ovrn
          leax 1,x
          stx >ovrn
          lda >aciadt
irq_keep:
          ldb >rtail
          incb
          cmpb >rhead
          beq irq_soft
          stb >irqtmp2
          clra
          ldb >rtail
          ldx #rxbuf
          leax d,x
          lda >irqtmp
          sta ,x
          ldb >irqtmp2
          stb >rtail
          rti
irq_soft:
          ldx >soft
          leax 1,x
          stx >soft
          rti

swih:
          ldd 10,s
          std >swipc
          lds #stack
          clra
          tfr a,dp
          andcc #$af
          ldx #switxt
          jsr puts
          ldd swipc
          jsr phex4
          jsr crlf
          jmp prompt_go

bantxt:
          fcc "M9"
          fcb $0d,$0a,$00
prtxt:
          fcc "* "
          fcb $00
switxt:
          fcc "SWI "
          fcb $00

          org $fff0
          fdb $ffff
          fdb swih
          fdb swih
          fdb iret
          fdb irqsvc
          fdb swih
          fdb iret
          fdb reset
