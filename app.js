'use strict';
// ENA4 koffiebar | versie: automatisch-v4.4-public.1
const UI_VERSION = 'automatisch-v4.4-public.1';
const BREWING_PAUSED = false;
const TEST_RECIPE = Object.freeze({product:"coffee",water:70,strength:"normal",temperature:"normal"});
let testMode=false, testAvailable=false;
function canChoose(drink){return (testMode?(testAvailable && drink.id==="coffee"):!BREWING_PAUSED);}
function shownRecipe(drink){return testMode && drink.id==="coffee"?TEST_RECIPE:(recipes[drink.id]||drink);}
const drinks = [
  {id:'espresso',name:'Espresso',kicker:'KLEIN & KRACHTIG',description:'Een klein kopje, een groot karakter.',water:40,strength:'normal',temperature:'high',double:false},
  {id:'coffee',name:'Koffie',kicker:'JE DAGELIJKSE FAVORIET',description:'Vol van smaak. Tijd om te genieten.',water:70,strength:'normal',temperature:'normal',double:false},
  {id:'2x_espresso',name:'Dubbele espresso',kicker:'TWEE KEER KARAKTER',description:'Twee espressi na elkaar. Hoeveelheid per bereiding instelbaar.',water:40,strength:null,temperature:'high',double:true},
  {id:'2x_coffee',name:'Dubbele koffie',kicker:'GENIET NOG EVEN DOOR',description:'Twee koffies na elkaar. Hoeveelheid per bereiding instelbaar.',water:70,strength:null,temperature:'normal',double:true}
];
const $ = s => document.querySelector(s);
const token = $('meta[name="ena4-token"]').content;
const strengthNames = {mild:'Mild',normal:'Middel',strong:'Sterk'};
const tempNames = {low:'Laag',normal:'Normaal',high:'Hoog'};
const alertNames = {coffee_ready:'Klaar voor koffie',energy_safe:'Energiespaarstand',active_rf_filter:'Waterfilter actief',no_beans:'Controleer de koffiebonen',water_tank_empty:'Vul het waterreservoir',fill_water:'Vul het waterreservoir',empty_grounds:'Leeg de koffieresidubak',tray_missing:'Plaats de lekbak',drip_tray_missing:'Plaats de lekbak',cleaning_alert:'Reiniging gevraagd',descale_alert:'Ontkalking gevraagd',filter_alert:'Filterwissel gevraagd',heating_up:'De machine warmt op',please_wait:'Even geduld'};
let favorites = new Set(['espresso']), recipes = {}, filter = 'all', selected = null;
let requestBusy = false, sending = false, machineStatus = null, cooldownUntil = 0, toastTimer;
let confirmation = null, statusError = '', demoMode = false, sessionExpired = false;
let cleaningRequest=null, cleaningSending=false, overviewTimer=null, overviewLoading=false;
try {
  const saved = JSON.parse(localStorage.getItem('ena4-favorites-v1'));
  if (Array.isArray(saved)) favorites = new Set(saved.filter(id => drinks.some(d => d.id === id)));
  const savedRecipes = JSON.parse(localStorage.getItem('ena4-recipes-v2'));
  for (const drink of drinks) {
    const r = savedRecipes?.[drink.id];
    if (r && Number.isInteger(r.water) && r.water >= 15 && r.water <= 240 && r.water % 5 === 0 && (drink.double?r.strength===null:Object.hasOwn(strengthNames,r.strength)) && Object.hasOwn(tempNames,r.temperature)) recipes[drink.id] = r;
  }
} catch {}

function savePreferences() {
  try { localStorage.setItem('ena4-favorites-v1',JSON.stringify([...favorites])); localStorage.setItem('ena4-recipes-v2',JSON.stringify(recipes)); } catch {}
}
function newRequestId() {
  // getRandomValues is available on the NAS's HTTP origin as well as HTTPS.
  const bytes=new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes,byte=>byte.toString(16).padStart(2,'0')).join('');
}
function secondsLeft() { return Math.max(0, Math.ceil((cooldownUntil-Date.now())/1000)); }
function setCooldown(seconds) { cooldownUntil = Math.max(cooldownUntil, Date.now()+seconds*1000); }
function toast(message) { clearTimeout(toastTimer); $('#toast').textContent=message; $('#toast').classList.remove('hidden'); toastTimer=setTimeout(()=>$('#toast').classList.add('hidden'),5000); }
async function api(path, body) {
  const response = await fetch('/api/'+path, {method:body?'POST':'GET',headers:{'X-ENA4-Token':token,...(body?{'Content-Type':'application/json'}:{})},...(body?{body:JSON.stringify(body)}:{}),cache:'no-store'});
  const data = await response.json();
  if (data.cooldown) setCooldown(data.cooldown);
  if (!response.ok) {
    const error=new Error(data.error || 'De lokale server kon de opdracht niet afronden.');
    error.outcome=[401,403].includes(response.status)?'not_sent':data.outcome;
    error.sessionExpired=response.status===403 && data.error==='Vernieuw de pagina om opnieuw te verbinden.';
    if(error.sessionExpired)sessionExpired=true;
    throw error;
  }
  return data;
}
function drawStatus() {
  const left=secondsLeft(), fresh=machineStatus && Date.now()/1000-machineStatus.checked_at < 90;
  let text;
  if (requestBusy) text=cleaningSending?'Machinestatus controleren en reiniging starten…':sending?'Machinestatus controleren en bereidingsmeldingen volgen…':'Gegevens ophalen bij je Jura…';
  else if (statusError) text=statusError;
  else if(testMode) text=testAvailable?'Eenmalige proef: koffie 70 ml · middel · normale temperatuur. Plaats een ruime beker en sluit J.O.E. af.':'De eenmalige proef is gebruikt. De zetknoppen zijn weer gepauzeerd.';
  else if(BREWING_PAUSED && !demoMode) text='Koffiezetten is gepauzeerd. Start de server met --test-70 voor de afgesproken proef.';
  else if (left) text=`Machineopdracht verwerkt. Controleer de Jura. Een nieuwe opdracht kan over ${left} seconden.`;
  else if (!machineStatus) text='Nog geen machinestatus ontvangen. Zet de Jura aan en sluit J.O.E. af.';
  else if (!fresh) text='De laatst gelezen status is verouderd. Vernieuw de status.';
  else if (machineStatus.ready) text='De Jura meldde: klaar voor koffie. Zet een kopje onder de uitloop.';
  else text='De Jura is nog niet klaar voor een bereiding. Controleer de meldingen op de machine.';
  const banner=$('#connection-banner');
  if(!banner.querySelector('span')) {
    banner.replaceChildren();const label=document.createElement('span'),refresh=document.createElement('button');
    refresh.type='button';refresh.addEventListener('click',()=>sessionExpired?location.reload():loadMachineData());banner.append(label,refresh);
  }
  banner.querySelector('span').textContent=(demoMode?'DEMO · geen machinebediening. ':'')+text;
  banner.querySelector('button').disabled=requestBusy;
  banner.querySelector('button').textContent=sessionExpired?'Pagina vernieuwen':'Vernieuwen';
  banner.classList.toggle('error',Boolean(statusError));
  const short=requestBusy?'Bezig…':statusError?'Geen verbinding':left?'Opdracht verstuurd':machineStatus?.ready && fresh?'Gereed · laatst gelezen':'Status controleren';
  $('.machine-pill').textContent=demoMode?'DEMO · geen machinebediening':short;
  $('.mini-info').textContent=demoMode?'Demomodus · zonder machine':short;
  $('#machine-state').textContent=short;
  for (const b of document.querySelectorAll('#refresh-status,#refresh-counters,#refresh-maintenance')) b.disabled=requestBusy;
  $('#start-cleaning').disabled=requestBusy || left>0 || testMode;
  if (confirmation && !sending && !$('#confirm-brew').classList.contains('hidden')) {
    $('#confirm-brew').disabled=requestBusy || left>0;
    $('#confirm-brew').textContent=left?`Wacht nog ${left} seconden`:demoMode?'Simulatie bevestigen':'Bevestigen en koffie zetten';
  }
}
function renderMachineAlerts() {
  let target=$('#machine-alerts');
  if(!target){ target=document.createElement('p'); target.id='machine-alerts'; $('#machine-view .panel').append(target); }
  const alerts=machineStatus?.active_alerts || [];
  target.textContent=alerts.length?'Meldingen: '+alerts.map(a=>Object.hasOwn(alertNames,a)?alertNames[a]:'Melding op de machine ('+a+')').join(' · '):'Geen actuele meldingen beschikbaar.';
}
async function loadMachineData() {
  if(overviewLoading || requestBusy)return;
  overviewLoading=true;requestBusy=true;drawStatus();
  $('#counter-updated').textContent='Gegevens uitlezen…';
  $('#maintenance-updated').textContent='Onderhoudsgegevens uitlezen…';
  try {
    // One HTTP request; the server keeps one Jura connection for ALL reads.
    const data=await api('snapshot');
    machineStatus=data.status;demoMode=data.demo;testMode=Boolean(data.test_mode);testAvailable=Boolean(data.test_available);statusError='';
    document.body.dataset.demo=String(demoMode);$('.demo').textContent=demoMode?'DEMO · NIET VERBONDEN':testMode?'EENMALIGE TEST · 70 ML':'LOKALE BEDIENING';
    const counters=data.counters, maintenance=data.maintenance;
    $('#counter-total').textContent=new Intl.NumberFormat('nl-NL').format(counters.total);
    const names={espresso:'Espresso',coffee:'Koffie','2x_espresso':'Dubbele espresso','2x_coffee':'Dubbele koffie',powderproduct:'Gemalen koffie'};
    $('#counter-list').replaceChildren();
    for(const [name,n] of Object.entries(counters.by_name)){const p=document.createElement('p'),label=document.createElement('span'),count=document.createElement('strong');label.textContent=names[name];count.textContent=new Intl.NumberFormat('nl-NL').format(n);p.append(label,count);$('#counter-list').append(p);}
    for(const [field,id] of [['cleaning','#maintenance-cleaning'],['filter_change','#maintenance-filter'],['descale','#maintenance-descale']])$(id).textContent=Number.isInteger(maintenance.percent[field])?maintenance.percent[field]+'%':'Niet gemeld';
    $('#maintenance-count').textContent=Number.isInteger(maintenance.counters.cleaning)?String(maintenance.counters.cleaning):'Niet gemeld';
    $('#counter-updated').textContent=(demoMode?'Voorbeeldgegevens · ':'Laatst uitgelezen: ')+new Date(counters.checked_at*1000).toLocaleTimeString('nl-NL');
    $('#maintenance-updated').textContent=(demoMode?'Voorbeeldgegevens · ':'Uitgelezen: ')+new Date(maintenance.checked_at*1000).toLocaleTimeString('nl-NL')+'. De website reset geen onderhoudstellers.';
  } catch(error) {
    statusError=error.message;machineStatus=null;
    $('#counter-updated').textContent='Niet bijgewerkt. '+error.message;
    $('#maintenance-updated').textContent='Niet bijgewerkt. '+error.message;
  } finally {overviewLoading=false;requestBusy=false;drawStatus();renderMachineAlerts();render();}
}
function scheduleDataRefresh() {
  clearTimeout(overviewTimer);
  overviewTimer=setTimeout(async()=>{
    try {if(!document.hidden)await loadMachineData();}
    finally {scheduleDataRefresh();}
  },60000);
}

function showCleaningResult(data, created=Date.now()/1000) {
  const result=data.message || data.error || 'Controleer de machine.';
  $('#cleaning-result').textContent='Laatste startverzoek '+new Date(created*1000).toLocaleString('nl-NL')+' · '+result;
}
async function restoreCleaningResult() {
  try {
    const data=await api('last-cleaning');
    if(!data.available)return;
    showCleaningResult(data.result,data.created);
  } catch {/* Local history may be temporarily locked; never repeat a start. */}
}
function updateCleaningConfirmation() {
  $('#confirm-cleaning').disabled=cleaningSending || !cleaningRequest || !['#cleaning-attended','#cleaning-prepared','#cleaning-tablet'].every(id=>$(id).checked);
}
function openCleaning() {
  if(requestBusy || secondsLeft() || testMode)return;
  cleaningRequest={request_id:newRequestId(),confirmation:'start-cleaning'};
  for(const id of ['#cleaning-attended','#cleaning-prepared','#cleaning-tablet'])$(id).checked=false;
  $('#cleaning-preparation').classList.remove('hidden');
  $('#confirm-cleaning').classList.remove('hidden');
  $('#confirm-cleaning').textContent=demoMode?'Simulatie bevestigen':'Bevestigen en reiniging starten';
  $('#cleaning-dialog-result').textContent=demoMode?'Demonstratie: er wordt niets naar een machine verstuurd.':'';
  $('#close-cleaning').textContent='Annuleren';updateCleaningConfirmation();$('#cleaning-dialog').showModal();
}
async function sendCleaning() {
  if(requestBusy || cleaningSending || !cleaningRequest || $('#confirm-cleaning').disabled || secondsLeft())return;
  const request=cleaningRequest;
  cleaningSending=true;requestBusy=true;
  $('#confirm-cleaning').disabled=true;$('#close-cleaning').disabled=true;
  $('#cleaning-preparation').inert=true;$('#cleaning-dialog-result').textContent='Status controleren en startopdracht versturen…';drawStatus();
  let mayHaveStarted=false;
  try {
    const data=await api('start-cleaning',request);
    mayHaveStarted=!data.demo && data.accepted===true;
    $('#cleaning-dialog-result').textContent=data.message;showCleaningResult(data);
  } catch(error) {
    mayHaveStarted=error.outcome!=='not_sent';
    if(mayHaveStarted)setCooldown(90);
    const result={error:error.message+(mayHaveStarted?' Controleer de machine voordat je verdergaat. Er wordt niet opnieuw gestart.':''),outcome:mayHaveStarted?'unknown':'not_sent'};
    $('#cleaning-dialog-result').textContent=result.error;showCleaningResult(result);
  } finally {
    cleaningSending=false;requestBusy=false;cleaningRequest=null;machineStatus=null;
    $('#cleaning-preparation').inert=false;$('#confirm-cleaning').classList.add('hidden');
    $('#close-cleaning').disabled=false;$('#close-cleaning').textContent='Sluiten';drawStatus();
  }
  if(mayHaveStarted)await loadMachineData();
}
function render() {
  const shown=drinks.filter(d=>filter!=='favorites'||favorites.has(d.id));
  $('#drink-count').textContent=String(shown.length).padStart(2,'0')+' SPECIALITEITEN';
  $('#drinks').innerHTML=shown.length?shown.map(d=>`<article class="drink-card"><button class="favorite" data-favorite="${d.id}" aria-label="${d.name} ${favorites.has(d.id)?'verwijderen uit':'toevoegen aan'} favorieten" aria-pressed="${favorites.has(d.id)}"><svg class="icon"><use href="#i-heart"/></svg></button><button type="button" class="drink-art" data-drink="${d.id}" ${!canChoose(d)?'disabled':''} aria-label="${d.name} kiezen">${cupSVG(d)}</button><div class="card-copy"><div class="card-kicker">${testMode && d.id==='coffee'?'EENMALIGE VERGELIJKING':d.kicker}</div><h2><button type="button" class="drink-title" data-drink="${d.id}" ${!canChoose(d)?'disabled':''} aria-label="${d.name} instellingen openen">${d.name}</button></h2><p class="card-description">${d.description}</p><div class="card-meta"><span>${d.double?'2 × '+shownRecipe(d).water+' ml':shownRecipe(d).water+' ml'}</span><span class="beans">${d.double?'PER BEREIDING':strengthNames[shownRecipe(d).strength]}</span></div><button class="prepare" data-drink="${d.id}" ${!canChoose(d)?'disabled':''} aria-label="${d.name} instellen">${canChoose(d)?(testMode?'Test 70 ml klaarzetten':'Instellen'):'Tijdelijk gepauzeerd'} <span>↗</span></button></div></article>`).join(''):'<div class="empty">Nog geen favorieten.<br><br>Voeg een koffie toe met het hartje op de kaart.</div>';
  document.querySelectorAll('[data-filter]').forEach(b=>{b.classList.toggle('active',b.dataset.filter===filter);b.setAttribute('aria-pressed',String(b.dataset.filter===filter));});
}
function showView(view) {
  const machine=view==='machine'; $('#coffee-view').classList.toggle('hidden',machine); $('#machine-view').classList.toggle('hidden',!machine);
  $('#page-title').textContent=machine?'Klein van stuk. Jouw Jura.':view==='favorites'?'Altijd jouw favoriet.':'Jouw koffiemoment.';
  $('#page-subtitle').textContent=machine?'De machine achter jouw dagelijkse ritueel.':view==='favorites'?'Jouw favoriete koffies, bij elkaar.':'Kies je favoriet. Stel hem af. Neem even de tijd.';
  $('#crumb').textContent=machine?'Machine':view==='favorites'?'Favorieten':'Koffiebar';
  document.querySelectorAll('.nav-button').forEach(b=>{const active=b.dataset.view===view;b.classList.toggle('active',active);if(active)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
  if(!machine){filter=view==='favorites'?'favorites':'all';render();}
}
function setSegment(group,value) {$(group).querySelectorAll('button').forEach(b=>{b.classList.toggle('selected',b.dataset.value===value);b.setAttribute('aria-pressed',String(b.dataset.value===value));});}
function openDrink(id) {
  if(sending)return;
  selected=drinks.find(d=>d.id===id); if(!selected||!canChoose(selected))return;
  const recipe=shownRecipe(selected); confirmation=null;
  $('#drink-title').textContent=selected.name;$('#modal-sub').textContent=testMode?'Vast testrecept, gelijk aan jouw J.O.E.-instellingen.':selected.description;$('#modal-cup').innerHTML=cupSVG(selected);
  $('#water').disabled=testMode;
  document.querySelectorAll('.segments button').forEach(b=>b.disabled=testMode);
  $('#water').value=recipe.water;$('#water-value').textContent=recipe.water+' ml';$('#per-cup').textContent=selected.double?'per bereiding':'';
  $('#strength-control').classList.toggle('hidden',selected.double);if(!selected.double)setSegment('#strength',recipe.strength);setSegment('#temperature',recipe.temperature);
  $('#settings').classList.remove('hidden');$('#brewing').classList.add('hidden');$('#drink-dialog').showModal();
}
function showConfirmation() {
  if(!selected||!canChoose(selected))return;
  confirmation=testMode?{request_id:newRequestId(),...TEST_RECIPE}:{request_id:newRequestId(),product:selected.id,water:Number($('#water').value),strength:selected.double?null:$('#strength .selected').dataset.value,temperature:$('#temperature .selected').dataset.value};
  if(!testMode){recipes[selected.id]={water:confirmation.water,strength:confirmation.strength,temperature:confirmation.temperature};savePreferences();}render();
  $('#settings').classList.add('hidden');$('#brewing').classList.remove('hidden');$('#brewing-title').textContent=selected.name;
  $('#brew-state').textContent=demoMode?'Alleen een simulatie':'Staat je kopje klaar?';
  $('#brew-summary').textContent=(selected.double?`2 × ${confirmation.water} ml · totaal ingesteld ${2*confirmation.water} ml · Geen aparte sterktekeuze`:`${confirmation.water} ml · ${strengthNames[confirmation.strength]}`)+` · Temperatuur ${tempNames[confirmation.temperature].toLowerCase()}`;
  $('#brew-description').textContent=demoMode?'Er wordt geen verbinding met een Jura gemaakt.':selected.double?'De Jura voert twee bereidingen na elkaar uit. De hoeveelheid staat per bereiding ingesteld.':'Na je bevestiging controleert de server eerst de machinestatus.';
  $('#cup-reminder').textContent=selected.double?'Plaats een beker die het ingestelde totaal kan opvangen, of verwissel het kopje vóór de tweede bereiding. Blijf bij de machine.':'Zet een passend kopje onder de uitloop en blijf bij de machine.';
  $('#confirm-brew').classList.remove('hidden');$('#cup-reminder').classList.remove('hidden');$('#finish-demo').textContent='Terug naar instellingen';drawStatus();
}
async function sendBrew() {
  if(!selected||!canChoose(selected))return;
  if(!confirmation||sending||requestBusy||secondsLeft())return;
  const request=confirmation;sending=true;requestBusy=true;if(testMode)testAvailable=false;render();
  $('#drink-dialog').classList.add('pending');$('#close-dialog').disabled=true;$('#finish-demo').disabled=true;$('#confirm-brew').disabled=true;
  $('#brew-state').textContent='Status controleren en bereiding volgen…';$('#confirm-brew').textContent='Even geduld…';drawStatus();
  let refreshAfterBrew=false;
  try {
    const data=await api('brew',request);$('#brew-state').textContent=data.demo?'Simulatie verwerkt':data.completed?'Jura meldt gereed':'Controleer je Jura';$('#brew-description').textContent=data.message;
    refreshAfterBrew=data.completed===true && !data.demo;
  } catch(error) {
    // A lost HTTP response may follow a physically started brew. Never retry.
    if(error.outcome!=='not_sent')setCooldown(90);
    $('#brew-state').textContent=error.outcome==='not_sent'?'Niet verstuurd':'Controleer je Jura';
    $('#brew-description').textContent=error.sessionExpired?'De server is opnieuw gestart. Vernieuw de pagina en kies je koffie opnieuw. Er is niets naar de machine verstuurd.':error.message+' Er wordt niet automatisch opnieuw gezet.';
  } finally {
    sending=false;requestBusy=false;confirmation=null;machineStatus=null;statusError='';
    $('#drink-dialog').classList.remove('pending');$('#close-dialog').disabled=false;$('#finish-demo').disabled=false;
    $('#confirm-brew').classList.add('hidden');$('#cup-reminder').classList.add('hidden');$('#finish-demo').textContent=sessionExpired?'Pagina vernieuwen':'Terug naar mijn koffie';drawStatus();
  }
  if(refreshAfterBrew)await loadMachineData();
}
document.addEventListener('click',event=>{
  const nav=event.target.closest('[data-view]');if(nav)showView(nav.dataset.view);
  const tab=event.target.closest('[data-filter]');if(tab){filter=tab.dataset.filter;render();}
  const heart=event.target.closest('[data-favorite]');if(heart){const id=heart.dataset.favorite;favorites.has(id)?favorites.delete(id):favorites.add(id);savePreferences();render();}
  const drink=event.target.closest('[data-drink]');if(drink&&!drink.disabled)openDrink(drink.dataset.drink);
  const segment=event.target.closest('.segments button');if(segment)setSegment('#'+segment.parentElement.id,segment.dataset.value);
});
$('#water').addEventListener('input',()=>$('#water-value').textContent=$('#water').value+' ml');
$('#close-dialog').onclick=()=>{if(!sending)$('#drink-dialog').close();};
$('#drink-dialog').addEventListener('cancel',e=>{if(sending)e.preventDefault();});
$('#drink-dialog').addEventListener('close',()=>{confirmation=null;});
$('#start-demo').onclick=showConfirmation;$('#confirm-brew').onclick=sendBrew;
$('#finish-demo').onclick=()=>{if(sending)return;if(sessionExpired){location.reload();return;}if(confirmation){confirmation=null;$('#settings').classList.remove('hidden');$('#brewing').classList.add('hidden');}else $('#drink-dialog').close();};
$('#about-button').onclick=()=>$('#about-dialog').showModal();$('#close-about').onclick=()=>$('#about-dialog').close();
$('#refresh-status').onclick=loadMachineData;$('#refresh-counters').onclick=loadMachineData;
$('#refresh-maintenance').onclick=loadMachineData;
$('#start-cleaning').onclick=openCleaning;$('#confirm-cleaning').onclick=sendCleaning;
for(const id of ['#cleaning-attended','#cleaning-prepared','#cleaning-tablet'])$(id).addEventListener('change',updateCleaningConfirmation);
$('#close-cleaning').onclick=()=>{if(!cleaningSending)$('#cleaning-dialog').close();};
$('#cleaning-dialog').addEventListener('cancel',e=>{if(cleaningSending)e.preventDefault();});
$('#cleaning-dialog').addEventListener('close',()=>{cleaningRequest=null;});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)loadMachineData();});
render();drawStatus();loadMachineData().then(restoreCleaningResult).finally(scheduleDataRefresh);setInterval(drawStatus,1000);

function cupSVG(d){const tall=d.id.includes('coffee');return `<svg class="cup" viewBox="0 0 220 165" aria-hidden="true"><defs><linearGradient id="cup-${d.id}" x1="0" x2="1"><stop offset="0" stop-color="#e1e2d9"/><stop offset=".35" stop-color="#fffef7"/><stop offset=".75" stop-color="#f2f1e7"/><stop offset="1" stop-color="#d5d7cb"/></linearGradient><radialGradient id="coffee-${d.id}"><stop stop-color="#b2743c"/><stop offset=".7" stop-color="#80461f"/><stop offset="1" stop-color="#c39156"/></radialGradient></defs><ellipse cx="109" cy="139" rx="69" ry="10" fill="#666f55" opacity=".13"/><ellipse cx="109" cy="131" rx="75" ry="13" fill="#eceee2"/><ellipse cx="109" cy="127" rx="69" ry="10" fill="#fffef6"/><ellipse cx="109" cy="126" rx="46" ry="6" fill="#c7caba" opacity=".65"/><g transform="translate(${tall?0:8},${tall?0:14}) scale(${tall?1:.92})"><path d="M152 57h11c31 0 27 46-5 46h-12" fill="none" stroke="#dadcd0" stroke-width="12"/><path d="M153 56h10c26 0 23 40-7 40" fill="none" stroke="#f9f9ee" stroke-width="7"/><path d="M57 53h104l-9 49c-3 15-18 25-43 25s-41-10-44-25z" fill="url(#cup-${d.id})"/><ellipse cx="109" cy="53" rx="52" ry="14" fill="#fffef7"/><ellipse cx="109" cy="54" rx="45" ry="10" fill="url(#coffee-${d.id})"/><ellipse cx="109" cy="54" rx="40" ry="8" fill="none" stroke="#d7a367" stroke-width="1" opacity=".7"/><path d="M72 70l5 30c2 8 8 13 15 16" stroke="#fff" fill="none" stroke-width="3" opacity=".7"/></g>${d.double?'<rect x="143" y="112" width="34" height="23" rx="11" fill="#fafaf1"/><text x="160" y="128" font-size="11" text-anchor="middle" fill="#5b6351" font-family="sans-serif">2×</text>':''}</svg>`}
