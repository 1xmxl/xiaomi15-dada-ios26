"""Keep the original SSC dispatcher and add conservative eligibility checks."""
from pathlib import Path
import shutil
def apply(ov):
    dev=ov/'bsd/dev'
    sc=dev/'v103_sensors_inc/annibale_sensors_ssc.inc'
    shutil.copyfile(Path(__file__).with_name('ssc113.h'),dev/'ssc113.h')
    s=sc.read_text('utf8')
    def one(a,b):
        nonlocal s
        assert s.count(a)==1,(a,s.count(a))
        s=s.replace(a,b)
    one('static void\nssc_qrtr_rx', '#include "../ssc113.h"\nstatic void\nssc_qrtr_rx')
    one('if(end!=length)dada_ssc_packet112(3);','if(!envelope113(p,length,current))dada_ssc_packet112(3);')
    one('if(t!=2u || l<2u)dada_ssc_packet112(3);','/* Envelope checked independently of dispatch. */')
    one('if (at + l > end) break;\n\t\t\t/* Envelope','if (at + l > end) { dada_ssc_packet112(3); break; }\n\t\t\t/* Envelope')
    # Even a failed read that consumed the very last byte disqualifies a packet.
    for start,end in [('ssc_decode_event_msg(const','if(r.pos!=r.len)'),('ssc_handle_std_sensor_event(const','if (n == 0)')]:
        i=s.index(start);j=s.index(end,i)
        part=s[i:j].replace('break;', '{ dada_ssc_packet112(3); break; }')
        part=part.replace('r.pos = end;', 'if(r.pos!=end)dada_ssc_packet112(3);\n            r.pos = end;')
        part=part.replace('(void)ssc_decode_suid(r.buf + r.pos, (size_t)flen, &uid);','if (!ssc_decode_suid(r.buf + r.pos, (size_t)flen, &uid)) dada_ssc_packet112(3);')
        part=part.replace('uint32_t field =','if(!(tag>>3) || (tag>>3)>0x1fffffffu)dada_ssc_packet112(3);\n        uint32_t field =')
        part=part.replace('uint32_t ef =','if(!(etag>>3) || (etag>>3)>0x1fffffffu)dada_ssc_packet112(3);\n                uint32_t ef =')
        part=part.replace('msg_id = (uint32_t)ev;', 'if(ev>0xffffffffu)dada_ssc_packet112(3);\n                    msg_id = (uint32_t)ev;')
        s=s[:i]+part+s[j:]
    sc.write_text(s,encoding='utf8',newline='\n')
    ad=dev/'redwood_adsp.c'
    s=ad.read_text('utf8')
    one('bool motion112=false, any112=false;', 'bool motion112=false, any112=false, nonmotion113=false;')
    one('if (cur_kick != loop_kick_gen) {','bool sawkick113=cur_kick!=loop_kick_gen;\n        if (cur_kick != loop_kick_gen) {')
    one('if(kind==P_MOTION)motion112=true;else veto112=true;', 'if(kind==P_MOTION)motion112=true;else nonmotion113=veto112=true;')
    one('if(from!=CHANNEL_QRTR){\n                veto112=true;', 'if(from!=CHANNEL_QRTR){\n                nonmotion113=veto112=true;')
    one('qualify112(&l112,now_us(),motion112,veto112 ||\n                __atomic_load_n(&link_kick_gen,__ATOMIC_ACQUIRE)!=loop_kick_gen);',
        """bool kick113=sawkick113 || __atomic_load_n(&link_kick_gen,__ATOMIC_ACQUIRE)!=loop_kick_gen;
            reasons113(&l112,dark,sync_w!=0,only_play||saw_play_done_pkt,kick113,nonmotion113);
            qualify112(&l112,now_us(),motion112,veto112||kick113);""")
    one('bzero(l112.p,sizeof(l112.p));',r"""redwood_tl("D113 veto dark=%u sync=%u play=%u kick=%u nonmotion=%u\n",
                    l112.dark,l112.sync,l112.play,l112.kick,l112.nonmotion);
                l112.dark=l112.sync=l112.play=l112.kick=l112.nonmotion=0;
                bzero(l112.p,sizeof(l112.p));""")
    ad.write_text(s,encoding='utf8',newline='\n')
