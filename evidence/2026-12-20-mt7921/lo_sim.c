/* sdr_lo_mt7961() of driver/sdr_rf.c on a simulated synthesizer: slow, endless and out-of-range calibrations, and a bridge error at every write.
 *   sed -n '/^static void sdr_lo_mt7961/,/^}/p' driver/sdr_rf.c > fn.h; gcc -w -I. -o lo_sim lo_sim.c && ./lo_sim */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdbool.h>
#include <string.h>
typedef uint32_t u32; typedef uint8_t u8; typedef uint16_t u16;
#define BIT(n) (1u<<(n))
#define EIO 5
#define dev_err(d,...) (void)0
struct m { struct { int dev; } mt76; }; struct mt7921_sdr { int err; struct m *dev; };
static u32 R[0x1000]; static int t_us, go_at, dur, sticky, cals, failw; static u32 res, oldres;
static u32 cur(void){ return !cals?oldres: t_us-go_at>=dur? res : 0x20000000u+((u32)(t_us-go_at)*7919u<<12); }
static u32 sdr_rf_rd(struct mt7921_sdr*s,u8 p,u16 a){ if(s->err)return 0;
 if(a==0xd74)return cur(); if(a==0xd78)return cals&&t_us-go_at>=dur?3:(t_us/1000)&7; if(a==0xd7c)return (sticky||(cals&&t_us-go_at>=dur))?BIT(21):0; return R[a]; }
static void sdr_rf_wr(struct mt7921_sdr*s,u8 p,u16 a,u32 v){ if(s->err)return; if(failw&&!--failw){s->err=-110;return;}
 if(a==0xcc4&&(v&BIT(29))&&!(R[a]&BIT(29))){go_at=t_us;cals++;} if(a==0xca8)v&=~BIT(31); R[a]=v; }
static void sdr_rf_upd(struct mt7921_sdr*s,u8 p,u16 a,u32 c,u32 v){ sdr_rf_wr(s,p,a,(sdr_rf_rd(s,p,a)&~c)|v); }
static void usleep_range(int a,int b){ t_us+=a; }
#include "fn.h"
static struct m M; static void reset(void){memset(R,0,sizeof R);R[0xcc4]=0xfeb3;t_us=1000000;cals=0;dur=300;sticky=1;failw=0;res=0x4a128500;oldres=0x4350d500;}
static int tune(void){struct mt7921_sdr s={0,&M}; sdr_lo_mt7961(&s,0x1234567,99); return s.err;}
int main(void){int e;
 reset();e=tune();printf("normal, fast calibration:        err %d, code taken over %u (want 0, 3)\n",e,R[0xc0c]>>22&7);
 reset();dur=7300;e=tune();printf("slow 7 ms, DONE sticky:          err %d, code %u (want 0, 3)\n",e,R[0xc0c]>>22&7);
 reset();dur=1<<30;e=tune();printf("never finishes, DONE sticky:     err %d (want -5)\n",e);
 u32 rl[]={0xffff8500,0x00003500,0xfffff400,0x00000400};for(int i=0;i<4;i++){reset();res=rl[i];printf("end of range %08x:           err %d (want -5)\n",rl[i],tune());}
 int bad=0,n;for(n=1;n<40;n++){reset();failw=n;if(!tune())break;failw=0;int c0=cals;dur=300;e=tune();if(e||cals!=c0+1||R[0x240]>>28||R[0xcc4]!=0xfeb3||(R[0xc0c]>>22&7)!=3)bad++;}
 printf("bridge error at each of %d writes, then a tune: %d left in a wrong state (want 0)\n",n-1,bad);return 0;}
