from analysis import *
data=[]
for z in Z:
 h=min(H,key=lambda a:abs(z['t']-a['t']))
 data.append([z['t'],z['p'],z['x'],h['skin'],h['battery'],z['p_cap']/1e6,z['x_cap']/1e6])
html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>小米 15 · 安卓温度与频率上限</title>
<style>body{margin:0 auto;padding:3vw;max-width:1030px;background:#f4f6f9;color:#172941;font:16px/1.6 system-ui,"Microsoft Yahei"}article{border:1px solid #d8e0e9;padding:2.4%;border-radius:16px;background:white}h1{margin:4px 0;font-size:clamp(21px,3.2vw,32px)}p{margin:8px 0 16px}small{color:#51657c}button{color:#174977;border:1px solid #c8d5e1;background:white;border-radius:6px;padding:6px 12px;margin:4px;cursor:pointer}button:hover,button.on{color:white;background:#174977}svg{width:100%;touch-action:pan-y}input{width:99%}#reading{font-variant-numeric:tabular-nums;padding:10px;background:#f3f6f9;border-radius:8px}b{display:inline-block;margin-right:14px}text{font:15px system-ui;fill:#546980}a{color:#154d83}</style>
<small>小米 15　/　Android 17　/　Geekbench 5.5.1　/　2026-12-14</small><h1>芯片热点相近，两组核心的上限变化不同</h1>
<p>在开机后 312.05 秒，性能核组热点为 104.2°C，频率上限仍为 3.53 GHz。超大核组热点为 106.2°C，上限降到 2.25 GHz。下一次采样时，超大核上限已恢复至 4.32 GHz。</p>
<article><nav><button onclick="view(264,387,this)">全部热点记录</button><button onclick="view(288,346,this)">推定多核阶段</button><button onclick="view(309,315,this)">放大 312 秒附近</button><button onclick="view(332,340,this)">放大 337 秒附近</button></nav><div id="reading"></div>
<svg viewBox="0 0 950 455" id="plot"></svg><input type="range" aria-label="移动采样游标" id="slider">
<small>横轴为开机后的秒数。移动鼠标、点按图表或拖动游标查看同一轮读数。上图为温度，下图为软件允许的最高频率。低负载下实际请求频率可远低于上限。</small></article>
<p>这里用独立的热点采样流绘图，每轮约 0.29 秒。机身与电池采用时间最接近的安卓温控服务读数。各项按顺序读取，存在时间差。主统计表来自另一条独立采样流，两条记录的采样时刻不同。</p>
<script>
const d=DATA,colors=['','#007566','#ba451b','#7152ab','#556b81','#007566','#ba451b'],labels=['','性能核','超大核','机身','电池','性能核上限','超大核上限'];
const plot=document.querySelector('#plot'),slider=document.querySelector('#slider'),reading=document.querySelector('#reading');
let lo,hi,X;
function view(a,b,btn){
 document.querySelectorAll('button').forEach(i=>i.classList.toggle('on',i===btn));
 lo=d.findIndex(r=>r[0]>=a);hi=d.findLastIndex(r=>r[0]<=b);X=t=>68+860*(t-a)/(b-a);
 let y=(v,j)=>j<5?215-(v-30)*2.25:407-(v-1.5)*51;
 let s='';
 for(let j of [1,5])for(let v of j==1?[40,60,80,100]:[2,3,4]){
 let u=y(v,j);s+='<path stroke="#dce4ed" d="M68 '+u+'H928"/><text x="5" y="'+(u+5)+'">'+v+(j==1?'°C':' GHz')+'</text>'}
 for(let i=0;i<=5;i++){let t=a+(b-a)*i/5;s+='<text text-anchor="middle" x="'+X(t)+'" y="438">'+(+t.toFixed(1))+'</text>'}
 for(let k of [1,2,3,4,5,6]){let path='';for(let i=lo;i<=hi;i++){let x=X(d[i][0]),v=y(d[i][k],k);path+=i==lo?'M'+x+' '+v:k<5?'L'+x+' '+v:'H'+x+'V'+v}
 s+='<path fill="none" stroke-width="2" stroke="'+colors[k]+'" d="'+path+'"/>'}
 plot.innerHTML=s+'<path id="cursor" stroke="#172941" stroke-dasharray="4 3" d="M0 18V408"/>';
 slider.min=lo;slider.max=hi;show(d.findIndex(r=>r[0]>=(a>320?337:312.05)));
 plot.onpointermove=plot.onpointerdown=e=>{let r=plot.getBoundingClientRect(),px=(e.clientX-r.left)*950/r.width,i=lo;while(i<hi&&X((d[i][0]+d[i+1][0])/2)<px)i++;show(i)}
}
function show(i){let r=d[i];slider.value=i;document.querySelector('#cursor').setAttribute('transform','translate('+X(r[0])+',0)');reading.innerHTML='<b>'+r[0].toFixed(2)+' 秒</b>'+r.slice(1).map((v,k)=>(k===4?'<br>':'')+'<b style="color:'+colors[k+1]+'">'+labels[k+1]+' '+v.toFixed(k<4?1:2)+(k<4?'°C':' GHz')+'</b>').join('')}
slider.oninput=()=>show(+slider.value);document.querySelectorAll('button')[1].click()
</script></html>"""
P('timeline.html').write_text(html.replace('DATA',json.dumps(data)),encoding='utf8')

