/* PyFLASH/ui/static/tutorial-lessons.js - PyFLASH's tutorials, as data, plus the wiring that installs the
   tutorial kit and the Help button. Placed in the page by PyFLASH/ui/tutorials.py (inject_tutorials).
   All "title" and "say" text is shown to users: it is DRAFT wording until Jamie has reviewed it.

   Controls are named by their Streamlit key: K('ui_region') is the widget whose key is ui_region.
   Every step lists the registry names it teaches in `covers` (widget keys, 'page:<view>', 'fold:<key>',
   'function:<action>', 'fn:<control>' for the plot editor, and agent action names); the browser test
   checks that together the lessons cover every one. */
(function(){
'use strict';
if(window.PyFLASH&&window.PyFLASH.tutorials)return;
const CFG=window.PYFLASH_TUTORIAL_CONFIG||{};
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const drawn=node=>!!node&&node.getClientRects().length>0;
const find=selector=>{const all=[...document.querySelectorAll(selector)];return all.find(drawn)||all[0]||null;};
async function until(test,ms=20000){const end=Date.now()+ms;while(Date.now()<end){try{if(test())return true;}catch{}await wait(100);}throw new Error('Timed out waiting for the page');}
// Streamlit is idle when its script has finished running; wait for that to hold briefly.
async function idle(ms=30000){const end=Date.now()+ms;let calm=0;
  while(Date.now()<end){const app=document.querySelector('[data-testid=stApp]');
    calm=app&&app.getAttribute('data-test-script-state')!=='running'?calm+1:0;if(calm>=4)return;await wait(120);}}

/* ---------- naming controls ---------- */
// Streamlit gives each keyed widget the class st-key-<key>, with characters other than letters, digits, _ and - as '-'.
const K=key=>'.st-key-'+String(key).replace(/[^A-Za-z0-9_-]/g,'-');
// The plot editor's keys carry a short hash of the function (function_workbench._key); this is the same SHA-1.
function sha1(text){
  const rol=(n,s)=>(n<<s)|(n>>>(32-s)),bytes=new TextEncoder().encode(text),n=bytes.length,w=[];
  for(let i=0;i<n;i++)w[i>>2]|=bytes[i]<<(24-(i%4)*8);
  w[n>>2]|=0x80<<(24-(n%4)*8);w[(((n+8)>>6)<<4)+15]=n*8;
  let h=[0x67452301,0xEFCDAB89,0x98BADCFE,0x10325476,0xC3D2E1F0];
  for(let i=0;i<w.length;i+=16){const W=[];let [a,b,c,d,e]=h;
    for(let t=0;t<80;t++){W[t]=t<16?(w[i+t]|0):rol(W[t-3]^W[t-8]^W[t-14]^W[t-16],1);
      const f=t<20?(b&c)|(~b&d):t<40?b^c^d:t<60?(b&c)|(b&d)|(c&d):b^c^d;
      const k=t<20?0x5A827999:t<40?0x6ED9EBA1:t<60?0x8F1BBCDC:0xCA62C1D6;
      const next=(rol(a,5)+f+e+k+(W[t]|0))|0;e=d;d=c;c=rol(b,30);b=a;a=next;}
    h=h.map((v,j)=>(v+[a,b,c,d,e][j])|0);}
  return h.map(v=>(v>>>0).toString(16).padStart(8,'0')).join('');
}
const EVENT_NAMES=new Set(['reset','run','restore','template','replay','apply_representatives']);
const fnKey=(action,name)=>((EVENT_NAMES.has(name)||name.startsWith('table_'))?'_function_event_':'ui_fn_')+sha1('action:'+action).slice(0,10)+'_'+name;
const FN=(action,name)=>K(fnKey(action,name));
const FOLD=(key,namespace='')=>K('ui_fold_'+namespace+key);
const PAGE=view=>'[data-testid=stSidebarUserContent] a[data-testid=stPageLink-NavLink][href'+(view==='explore'?'=""':'$="'+view+'"')+']';
const VIEWS=['workspace','folders','groups','process','explore','figures','images','export','functions'];
const here=()=>{const last=location.pathname.split('/').filter(Boolean).pop()||'explore';return VIEWS.includes(last)?last:'explore';};

/* ---------- driving Streamlit widgets the way a person does ---------- */
const setter=node=>Object.getOwnPropertyDescriptor(node.localName==='textarea'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set;
async function type(selector,value){
  const node=find(selector);if(!node)throw new Error('Not on screen: '+selector);
  node.focus();setter(node).call(node,String(value));node.dispatchEvent(new Event('input',{bubbles:true}));
  node.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,bubbles:true}));node.blur();
  await wait(300);await idle();
}
// Open a drop-down list and pick the option whose text starts with `text` (or the first other option).
async function pick(selector,text){
  const box=find(selector+' input');if(!box)throw new Error('Not on screen: '+selector);
  box.focus();box.click();
  await until(()=>[...document.querySelectorAll('[role=option]')].some(drawn),5000);
  const options=[...document.querySelectorAll('[role=option]')].filter(drawn);
  const choice=(text&&options.find(o=>o.textContent.trim().startsWith(text)))
    ||options.find(o=>o.getAttribute('aria-selected')!=='true'&&o.textContent.trim()!=='Select all')||options[0];
  choice.click();await wait(200);
  // A multiple-choice list stays open after a pick; close it so the next press reaches its control.
  // Only then: Escape on a closed single-choice list whose choices include an empty one clears it.
  if([...document.querySelectorAll('[role=option]')].some(drawn)){
    const input=find(selector+' input');
    input?.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',code:'Escape',keyCode:27,bubbles:true}));input?.blur();
  }
  await wait(300);await idle();
}
async function tick(selector){const label=find(selector+' label');if(!label)throw new Error('Not on screen: '+selector);label.click();await wait(300);await idle();}
async function choose(selector,text){const label=[...document.querySelectorAll(selector+' label')].find(l=>l.textContent.trim().startsWith(text));if(!label)throw new Error('No choice '+text);label.click();await wait(300);await idle();}
async function openFold(selector){const fold=find(selector+' details');if(fold&&!fold.open){fold.querySelector('summary').click();await wait(300);await idle();}}
const value=selector=>find(selector+' input')?.value??'';
const isOpen=selector=>Boolean(find(selector+' details')?.open);
const chosen=selector=>find(selector+' [data-baseweb=select]')?.textContent?.trim()??'';
const checked=selector=>Boolean(find(selector+' input')?.checked);

/* ---------- step builders ---------- */
function omit(object,...names){const copy={...object};for(const name of names)delete copy[name];return copy;}
// A plot editor's control is listed under its generic name (fn:run), not its per-plot key.
const generic=name=>{const m=/^(?:ui_fn_|_function_event_)[0-9a-f]{10}_(.+)$/.exec(name);return m?'fn:'+m[1]:name;};
const also=(more,names)=>[...new Set([...names,...(more.covers||[])].map(generic))];
// press: a button; pressing it finishes the step.
const press=(key,title,say,more={})=>({title,say,action:K(key)+' button',...omit(more,'covers'),covers:also(more,[key])});
// look: outline a control and explain it; the person presses Next.
const look=(key,title,say,more={})=>({title,say,target:K(key),...omit(more,'covers'),covers:also(more,[key])});
// go: open a page from the sidebar.
const go=(view,title,say,more={})=>({title,say,action:PAGE(view),...omit(more,'covers'),covers:also(more,['page:'+view])});
// fold: open a folded section.
// Done when the person opens it during this step. A section the app redraws already open (it remembers
// open sections) is not a step done; the person presses Next.
const fold=(key,title,say,more={})=>{const at=FOLD(key,more.namespace||'');let closed=false,opened=false;
  return {title,say,target:at,base:()=>{closed=false;opened=false;return '';},
    done:()=>{if(find(at+' details')&&!isOpen(at))closed=true;return isOpen(at)&&(closed||opened);},
    show:async()=>{await openFold(at);opened=true;},...omit(more,'covers','namespace'),covers:also(more,['fold:'+key])};};
// pickIn: choose from a drop-down list (text = the option to pick, or the first other one).
// Done once something other than the starting choice or an empty prompt ("Choose ...") is chosen; the
// starting choice can be read while the list is still being drawn, so the prompt never counts.
// When the step opens before its list is drawn (base is empty), the first choice seen is the starting one.
const pickIn=(key,title,say,text,more={})=>{let first;return {title,say,target:K(key),
  base:()=>{first=undefined;return chosen(K(key));},
  done:(ctx,base)=>{const now=chosen(K(key));if(!base&&first===undefined&&now)first=now;const start=base||first;
    return now!==''&&start!==undefined&&now!==start&&!/^Choose /.test(now);},
  show:()=>pick(K(key),text),...omit(more,'covers'),covers:also(more,[key])};};
// typeIn: type a value into a text box.
const same=(shown,wanted)=>shown===String(wanted)||(shown!==''&&String(wanted)!==''&&Number(shown)===Number(wanted));
const typeIn=(key,title,say,text,more={})=>({title,say,target:K(key),done:()=>same(value(K(key)),typeof text==='function'?text():text),
  show:()=>type(K(key)+' input',typeof text==='function'?text():text),...omit(more,'covers'),covers:also(more,[key])});
// option: choose one of a row of round choices.
const radioOn=(key,text)=>[...document.querySelectorAll(K(key)+' label')].some(l=>l.textContent.trim().startsWith(text)&&l.querySelector('input')?.checked);
const option=(key,title,say,text,more={})=>({title,say,target:K(key),done:()=>radioOn(key,text),show:()=>choose(K(key),text),...omit(more,'covers'),covers:also(more,[key])});
// card: choose a picture on Plots & pipelines.
const CARD=home=>'.pf-function-card[data-home="'+home+'"] > button';
const card=(home,actions,title,say,more={})=>({title,say,action:CARD(home),...omit(more,'covers'),covers:also(more,actions.map(a=>'function:'+a))});
// The right-hand side of the plot form, where results appear.
const resultArea=action=>find(FN(action,'appearance_open'))?.closest('[data-testid=stColumn]')||null;
const KP=prefix=>'[class*="st-key-'+prefix+'"]';
// Restore inputs is present for every shown result, even when there is no replay script.
const awaitResult=(action,title,say,more={})=>({title,say,target:()=>resultArea(action),done:()=>Boolean(find(FN(action,'restore'))),
  show:()=>until(()=>find(FN(action,'restore')),120000),...omit(more,'covers'),
  covers:also(more,['PyFLASH.ui.jobs.start_operation','PyFLASH.ui.jobs.read_job','PyFLASH.ui.jobs.latest_job'])});
// The region summary's download button appears once its background run finishes.
const SUMMARY=K('_control_event_8_export_004');
const summaryReady=(title,say)=>({title,say,target:K('_control_event_8_export_002'),
  done:()=>Boolean(find(SUMMARY)),show:()=>until(()=>find(SUMMARY),90000),covers:['_control_event_8_export_004']});
const alertWith=text=>()=>[...document.querySelectorAll('[data-testid=stMain] [data-testid=stAlert]')].find(n=>drawn(n)&&n.textContent.includes(text))||null;

/* ---------- lessons ---------- */
const GROUPS=[
  {id:'start',title:'Start here'},
  {id:'setup',title:'Open data and set up processing'},
  {id:'look',title:'Look at measurements'},
  {id:'figures',title:'Make figures and run analyses'},
  {id:'finish',title:'Export, style and repeat'},
  {id:'assistant',title:'Ask the assistant'},
];

const SIDEBAR_PAGES='[data-testid=stSidebarUserContent] [data-testid=stHorizontalBlock]';
const LESSONS=[
  /* ---------------- start here ---------------- */
  {id:'tour',group:'start',title:'Find your way around',minutes:2,summary:'Move between the pages, choose a region and find Help.',
    steps:[
      {title:'The pages',say:'The sidebar lists every page, from opening data to exporting results. Explore, Plots & pipelines and Export are the ones you will use most.',
        target:SIDEBAR_PAGES,workspace:'explore',covers:['page:figures','page:images']},
      look('ui_region','Region','Choose which brain region every page shows. Changing it starts no processing.'),
      fold('app.help','Workspace help','Open Workspace help for a one-line description of each page.'),
      go('workspace','Open Workspace','Press Workspace. This is where you open data or start from a folder of experiments.'),
      go('functions','Open Plots & pipelines','Press Plots & pipelines to choose a picture and make a figure.'),
      go('export','Open Export','Press Export to save tables, workbooks or the whole analysis.'),
      go('explore','Back to Explore','Press Explore to look at the measurements again.'),
      {title:'Your choices are kept',say:'PyFLASH saves your page choices as you work and brings them back next time you open it. Tutorials never change them.',
        target:()=>find('[data-testid=stSidebarUserContent] h3, [data-testid=stSidebarUserContent] strong'),
        covers:['PyFLASH.ui.workspace.checkpoint_session','PyFLASH.ui.workspace.read_recovery','PyFLASH.ui.workspace.set_preferences']},
      {title:'Tutorials',say:'Tutorials opens the list of guided walkthroughs.',target:'#pyflash-tutorials'},
      {title:'Help',say:'Help opens the manual, where you can search for a topic.',target:'#pyflash-help'},
    ]},

  {id:'whole-workflow',group:'start',title:'From data to a saved figure',minutes:5,summary:'Open the example, look at it, make a bar plot, keep its script and export the table.',
    steps:[
      fold('start.other','Other ways to open data','Open this section on Workspace.',{workspace:'workspace'}),
      press('_control_event_1_project_004','Open the example','Press Use simulated example. It opens 12 simulated subjects in two groups and moves to Explore.',
        {covers:['PyFLASH.ui.workspace.load_table']}),
      pickIn('ui_explore_distribution','Pick a measurement','Choose the measurement to compare between groups.','DAPI',{workspace:'explore'}),
      go('functions','Go to Plots & pipelines','Press Plots & pipelines.'),
      card('bars',['mean_bars'],'Choose a picture','Press Bars & subject points.',{workspace:'functions'}),
      pickIn(fnKey('mean_bars','data_cols'),'Choose the data','Pick the measurement to plot.','DAPI',{covers:['function:mean_bars']}),
      press(fnKey('mean_bars','run'),'Create the plot','Press Create plot. It runs in the background, so you can keep working.',{covers:['fn:run']}),
      awaitResult('mean_bars','Wait for the result','The figure appears here when the run finishes, usually within a few seconds.'),
      press(fnKey('mean_bars','replay'),'Keep the recipe','Press Download equivalent Python script. It makes the same figure again from the same data.',{covers:['fn:replay']}),
      go('export','Go to Export','Press Export.'),
      press('_control_event_8_export_002','Prepare the table','Press Prepare region summary to build a CSV of every subject\'s measurements.',
        {workspace:'export',covers:['PyFLASH.ui.services.export_summary_csv']}),
      summaryReady('Download it','When the file is ready, Download region summary appears below this button. Use it to save the CSV.'),
    ]},

  /* ---------------- open data and set up ---------------- */
  {id:'open-table',group:'setup',title:'Open a subject table',minutes:2,summary:'Paste the location of a CSV table, say which columns hold groups and subjects, and open it.',
    steps:[
      typeIn('ui_start_path','Paste a location','Paste the path to your data here. For this tutorial it is the example table that ships with PyFLASH.',()=>CFG.demoPath,
        {workspace:'workspace',covers:['_control_event_1_project_010']}),
      look('ui_control_1_project_011','Group column','The column that says which group each subject is in.'),
      look('ui_control_1_project_012','Subject column','The column that names each subject.'),
      press('_control_event_1_project_011','Open it','Press Open table. PyFLASH opens it and moves to Explore. A saved analysis (.pkl) shows Open analysis here instead.',
        {covers:['PyFLASH.ui.services.open_pickle','PyFLASH.ui.workspace.load_table']}),
      {title:'Ready to explore',say:'The table is open. The sidebar shows its name and how many subjects it has.',target:()=>find('[data-testid=stSidebarUserContent] h3, [data-testid=stSidebarUserContent] strong'),workspace:'explore'},
    ]},

  {id:'start-from-folders',group:'setup',title:'Start from experiment folders',minutes:2,summary:'What Workspace shows when you paste a folder of FLASH experiments, and how processing starts.',
    steps:[
      look('ui_start_path','Paste a folder','Paste a folder of FLASH experiments (or one experiment folder), or press Browse to choose it.',
        {workspace:'workspace',covers:['_control_event_1_project_010','PyFLASH.ui.services.discover_experiments','PyFLASH.ui.services.validate_experiment_folder']}),
      look('ui_start_path','Tick the experiments','A table lists each experiment with its animals and images. Tick Process for the ones to include; Status says why a folder is not ready.',
        {covers:['_start_experiments_table']}),
      look('ui_start_path','Name the groups','A second table lists the letters in the animal names (WT in WT1, WT2). Give each code a group name; leave it empty to leave that code out.',
        {covers:['_start_groups_table','PyFLASH.ui.services.build_conditions']}),
      look('ui_start_path','Options','Options holds the analysis name, object threshold, image import, a cache folder, and whether to process again.',
        {covers:['fold:start.options','ui_start_name','ui_start_threshold','ui_start_images','ui_start_cache','ui_start_rerun']}),
      look('ui_start_path','Process','Process N experiments starts processing in the background. A saved setup file (.json) shows Load setup instead, which restores folders and groups.',
        {covers:['_control_event_1_project_013','_control_event_1_project_012','PyFLASH.ui.jobs.start_processing','PyFLASH.ui.project_io.load_project']}),
    ]},

  {id:'other-ways',group:'setup',title:'Other ways to open data',minutes:3,summary:'Open a file by type, check what is loaded, and save or restore a project setup.',
    steps:[
      fold('start.other','Other ways to open data','Open this section on Workspace.',{workspace:'workspace'}),
      option('ui_control_1_project_001','Choose the input','Choose Subject table for a CSV file, or Saved analysis for a processed .pkl file.','Subject table'),
      typeIn('ui_open_path','File path','Type the file\'s path, or press Browse to choose it. Here it is the example table.',()=>CFG.demoPath,{covers:['_control_event_1_project_002']}),
      look('ui_control_1_project_007','Group and subject columns','A subject table needs the column that holds groups and the one that names subjects.',{covers:['ui_control_1_project_008']}),
      press('_control_event_1_project_003','Open data','Press Open data. PyFLASH opens it and moves to Explore.'),
      go('workspace','Back to Workspace','Press Workspace.'),
      fold('workspace.provenance','What is loaded','Open Loaded data and provenance to see the analysis, its groups and the file it came from.',
        {workspace:'workspace',covers:['PyFLASH.ui.services.batch_overview']}),
      fold('start.other','Project setup','Open Other ways to open data again; the right side holds the project setup.'),
      typeIn('ui_project_name','Name the project','Type a name. It names the analysis that processing builds.','My tutorial project'),
      press('_control_event_1_project_006','Save the setup','Press Save project setup to download the folders and groups as a small .json file.',{covers:['PyFLASH.ui.project_io.save_project']}),
      look('_control_event_1_project_005','Load a setup','Drop a saved setup file here, then press Restore setup to get its folders and groups back without processing.',
        {covers:['_control_event_1_project_009','PyFLASH.ui.project_io.load_project']}),
    ]},

  {id:'folders-groups-process',group:'setup',title:'Folders, groups and processing',minutes:4,summary:'The long way to set up processing: choose folders, define groups and start a run.',
    steps:[
      go('folders','Open Folders','Press Folders.'),
      look('ui_folder_root','Experiment root','Give the parent folder that holds your experiments, or press Browse.',
        {covers:['_control_event_2_experiments_001','PyFLASH.ui.services.discover_experiments']}),
      option('ui_folder_mode','Name folders yourself','Choose Name folders manually to list experiments in a table. Discover folders checks every folder in the root instead.','Name folders manually'),
      look('ui_folder_entries','The folder table','Give each experiment a name and its folder. Folder checks then say which are ready and why others are not.',
        {covers:['fold:folders.layout','PyFLASH.ui.services.validate_experiment_folder']}),
      fold('folders.processing','Processing options','Open Processing options.'),
      look('ui_folder_threshold','Settings','Set an optional cache folder, the object threshold and whether to import microscopy images.',
        {covers:['ui_folder_cache','ui_folder_images']}),
      look('_control_event_2_experiments_002','Use these folders','Use these folders saves the choice and moves to Groups once at least one folder is ready.'),
      go('groups','Open Groups','Press Groups.'),
      look('ui_group_design','The groups','Each row is one group: its full label, short name (the letters in the animal names), colour and bar style. The example has groups A and B.',
        {workspace:'groups',target:K('single_entries'),covers:['*_factor','PyFLASH.ui.services.build_conditions']}),
      pickIn('single_mode','Which groups to compare','Choose Versus control to compare each group with one control group.','Versus control'),
      look('single_control','Control group','Pick the control group. Explicit pairs lets you list pairs instead.',{covers:['*_control','*_pairs','*_mode']}),
      typeIn('single_explanation','Explanation','Optionally write a sentence for each group; <> is replaced by the group\'s label.','<> mice',{covers:['*_explanation']}),
      fold('groups.explanation','Check the sentences','Open Explanation expansion to read each group\'s sentence.',{covers:['PyFLASH.ui.services.preview_conditions']}),
      press('_control_event_3_conditions_001','Save groups','Press Save groups. PyFLASH checks them and moves to Process.'),
      go('process','Open Process','Press Process if it is not already open.'),
      fold('process.inputs','What will be processed','Processing inputs shows the project, folder, groups and settings.'),
      fold('process.advanced','Advanced','Open Advanced.'),
      look('ui_process_rerun','Process again','Reprocess cached analysis reads the experiment files again even when a cached copy exists; Reload microscopy images reloads images too.',
        {covers:['ui_process_reimport']}),
      look('_control_event_4_process_001','Start processing','Process experiments starts the run in the background once folders and groups are ready. This example has no experiment folders, so it stays grey.',
        {covers:['PyFLASH.ui.jobs.start_processing','fold:jobs.log','PyFLASH.ui.jobs.log_tail','open_job_*','job_replay_failed_*','PyFLASH.ui.jobs.read_job','PyFLASH.ui.jobs.latest_job'],
         note:'While it runs, the sidebar shows progress and a Live processing log; when it ends, Open completed analysis opens it in Explore.'}),
    ]},

  {id:'two-factor-groups',group:'setup',title:'Two-factor groups',minutes:2,summary:'Combine two groupings, such as genotype and treatment, into one design.',
    steps:[
      option('ui_group_design','Crossed design','Choose Crossed (two factors) on Groups.','Crossed',{workspace:'groups'}),
      look('cross1_factor','Two factors','Fill in each factor: its name and a table of its groups. PyFLASH combines them into every pairing.',{covers:['*_factor']}),
      look('ui_control_3_conditions_002','Compare within','Restrict comparisons to within one factor, for example compare treatments only within each genotype.',{covers:['*_mode','*_pairs','*_control']}),
      look('ui_control_3_conditions_003','Order of groups','Order groups by either factor on figures and tables.'),
      look('cross_explanation','Explanation','An optional sentence for each combined group; <> is replaced by its label.'),
    ]},

  /* ---------------- look at measurements ---------------- */
  {id:'explore',group:'look',title:'Explore measurements',minutes:3,summary:'Pick measurements, compare groups, highlight one subject and download the numbers.',
    steps:[
      look('ui_explore_groups','Groups','Limit both views to some groups. Leave all chosen to see everyone.',{workspace:'explore'}),
      pickIn('ui_explore_distribution','Distribution','Choose the measurement shown by group on the left.','DAPI',
        {covers:['ui_explore_search','*_search','PyFLASH.ui.services.summary_table'],note:'With more than 200 measurements a Find a measurement box appears above to narrow the lists.'}),
      pickIn('ui_explore_x','Horizontal axis','Choose the measurement across the right-hand view.'),
      pickIn('ui_explore_y','Vertical axis','Choose the measurement up the right-hand view.'),
      pickIn('ui_explore_subject','Highlight a subject','Choose a subject to mark it in both views. Clicking a point does the same.'),
      fold('explore.appearance','Appearance','Open Appearance. These choices change only how the two views look.',
        {covers:['ui_explore_height','ui_explore_point_size','ui_explore_font','ui_explore_legend','ui_explore_zero']}),
      {title:'One view at a time',say:'Tick Edit one view to change one view on its own.',target:K('ui_explore_local_appearance_open'),covers:['ui_explore_local_appearance_open'],
        done:()=>checked(K('ui_explore_local_appearance_open')),show:()=>tick(K('ui_explore_local_appearance_open'))},
      pickIn('ui_explore_appearance_view','Which view','Choose the view to change; its own settings appear below.'),
      fold('explore.measurements','The numbers','Open Measurements and missing values to see the table behind the views.'),
      press('_control_event_5_summary_001','Prepare the table','Press Prepare shown table to get these rows ready to download.'),
      {title:'Download',say:'When the files are ready, the downloads appear below this button. Use Download shown table for the CSV or Download table script to rebuild it.',
        target:K('_control_event_5_summary_001'),covers:['explore_download_table','explore_download_script'],
        done:()=>Boolean(find(K('explore_download_table'))),show:()=>until(()=>find(K('explore_download_table')),90000)},
    ]},

  /* ---------------- figures and analyses ---------------- */
  {id:'first-plot',group:'figures',title:'Make your first plot',minutes:4,summary:'Find a picture, fill its inputs, create it and read the result.',
    steps:[
      typeIn('ui_functions_search','Find a picture','Type what you want to show, for example bar.','bar',{workspace:'functions'}),
      pickIn('ui_functions_task','Or by task','Or pick the kind of work, such as Compare groups.','Compare groups'),
      card('bars',['mean_bars','superplot','linear_model_adjusted_means'],'Choose the card','Press Bars & subject points.'),
      look('ui_workflow_variant_bars','Plot type','Some cards hold several plots; choose one here. Keep Group means & subject points.',{covers:['ui_workflow_variant_*']}),
      pickIn(fnKey('mean_bars','data_cols'),'Measurements','Pick the measurement to plot.','Signal'),
      look(fnKey('mean_bars','selected_groups'),'Groups','Leave empty for all groups, or pick some.',{covers:['fn:selected_groups']}),
      look(fnKey('mean_bars','stats_test'),'Statistics','The test is chosen automatically unless you pick one.',{covers:['fn:*_mode']}),
      press(fnKey('mean_bars','run'),'Create plot','Press Create plot.',{covers:['fn:run']}),
      awaitResult('mean_bars','The result','The figure appears here when the run finishes. You can keep editing while it runs.'),
      {title:'Download the figure',say:'Each figure has its own download button. With several figures, Columns sets how many sit side by side.',
        target:KP('dl_'),covers:['dl_*','ui_preview_columns_*','ui_preview_page_*']},
      look(fnKey('mean_bars','restore'),'Restore inputs','Restore this run\'s inputs puts the exact inputs of this result back in the form.',{covers:['fn:restore']}),
      fold('function.record','What was run','Open Recorded settings and run log for the exact settings and log.',{namespace:'action:mean_bars:',
        covers:['fn:table_*'],note:'Plots that compute statistics also list their tables here, each with Download complete result table.'}),
      look(fnKey('mean_bars','reset'),'Start again','Reset inputs returns the form to the package defaults. Results are kept.',{covers:['fn:reset']}),
    ]},

  {id:'fine-tune',group:'figures',title:'Fine-tune a plot',minutes:3,summary:'Add settings, change the look of one figure, and read the function\'s own help.',
    steps:[
      card('bars',['mean_bars'],'Choose the card','Press Bars & subject points.',{workspace:'functions'}),
      fold('function.advanced','Advanced','Open Advanced.',{namespace:'action:mean_bars:'}),
      pickIn(fnKey('mean_bars','advanced_fields'),'More settings','Choose any other setting the function has; it appears with its default.',null,{covers:['fn:advanced_fields','fn:advanced_open']}),
      fold('function.empty_values','Exact empty values','For saved recipes you can record an explicit empty value: choose an Input to clear, then Use, then Apply empty value.',
        {namespace:'action:mean_bars:',covers:['fn:empty_fields','fn:empty_value_mode','fn:apply_empty_analysis']}),
      {title:'Edit appearance',say:'Tick Edit appearance to change the look of this figure only.',target:K(fnKey('mean_bars','appearance_open')),
        covers:['fn:appearance_open','fn:specific_appearance_open'],done:()=>checked(K(fnKey('mean_bars','appearance_open'))),show:()=>tick(K(fnKey('mean_bars','appearance_open')))},
      look(fnKey('mean_bars','appearance_fields'),'More appearance','Add more appearance options here. Clearing one works as for settings.',
        {covers:['fn:appearance_fields','fn:appearance_empty_fields','fn:appearance_empty_value_mode','fn:apply_empty_appearance']}),
      fold('function.inputs','Inputs for this run','Open this to see the exact values the next run will use.',{namespace:'action:mean_bars:'}),
      fold('function.reference','The function\'s help','Open Function reference to read the function\'s own help.',{namespace:'action:mean_bars:'}),
      look(fnKey('mean_bars','template'),'Python call','Download call template gives a Python call with the inputs left for you to fill in.',{covers:['fn:template']}),
    ]},

  {id:'compare-choices',group:'figures',title:'Compare analysis choices',minutes:3,summary:'Run one picture with several settings at once and pick the one to keep.',
    steps:[
      card('bars',['mean_bars'],'Choose the card','Press Bars & subject points.',{workspace:'functions'}),
      fold('function.advanced','Advanced','Open Advanced.',{namespace:'action:mean_bars:'}),
      fold('function.sweep','Compare analysis choices','Open Compare analysis choices.',{namespace:'action:mean_bars:'}),
      pickIn(fnKey('mean_bars','sweep_parameters'),'Settings to compare','Choose a setting to vary. A box appears for its values, one per line.',null,
        {covers:['fn:sweep_parameters','fn:sweep_values_*']}),
      look(fnKey('mean_bars','sweep_run'),'Run the grid','Compare these choices runs every combination in the background. Choices that did not change are reused.',
        {covers:['fn:sweep_run','PyFLASH.ui.jobs.start_sweep','PyFLASH.queue.run_action_grid','cancel_grid_*','PyFLASH.ui.jobs.cancel_job'],
         note:'While it runs, Cancel after this cell in the sidebar stops it and keeps the finished cells.'}),
      look(fnKey('mean_bars','sweep_run'),'Choose a result','The grid shows each choice. Pick an Outcome to compare, then a Choice to use and Use these settings to copy it into the form.',
        {covers:['ui_grid_outcome_*','ui_grid_promote_*','grid_apply_*','grid_replay_*','PyFLASH.ui.sweeps.promote_cell']}),
    ]},

  {id:'repeat-runs',group:'figures',title:'Reopen and repeat earlier work',minutes:2,summary:'Reopen a finished run, and make every figure in a saved specification.',
    steps:[
      card('bars',['mean_bars'],'Choose the card','Press Bars & subject points.',{workspace:'functions'}),
      pickIn(fnKey('mean_bars','data_cols'),'Measurements','Pick a measurement.','DAPI'),
      press(fnKey('mean_bars','run'),'Create plot','Press Create plot.'),
      awaitResult('mean_bars','Wait for it','The result appears here.'),
      fold('function.history','Saved runs','Open Saved runs. Every finished run in this session is listed.'),
      pickIn('ui_saved_workflow_run','Pick a run','Choose a completed run.'),
      press('_function_event_reopen_workflow','Reopen it','Press Reopen this run to show it again with its exact inputs.'),
      fold('function.specification','A saved specification','Open Run a saved figure specification.',{namespace:'saved_figure_specification:'}),
      look('ui_spec_path','Run a whole list','Give a specification file (or choose one), then Validate and run specification makes every figure it lists.',
        {covers:['_function_event_spec_upload','_function_event_spec_run','PyFLASH.queue.run_spec_queue']}),
      {title:'Run script',say:'The sidebar keeps the latest run. Download run script repeats it from the same inputs without the app.',
        target:KP('job_replay_'),covers:['job_replay_*','PyFLASH.ui.jobs.replay_request']},
    ]},

  {id:'pictures-compare',group:'figures',title:'Pictures for comparing groups',minutes:3,summary:'Bars, paired change, volcano, effect sizes and study tables.',
    steps:[
      card('paired',['paired_ratio'],'Paired measurements','Press Paired measurements: change within each subject, as a difference or ratio.',{workspace:'functions'}),
      card('volcano',['volcano'],'Volcano','Press Volcano: how much each measurement changes against how strong the evidence is.'),
      card('effects',['effect_forest','linear_model_coefficient_forest','association_coefficients'],'Effects & coefficients','Press Effects & coefficients: effect sizes and adjusted coefficients with their intervals.'),
      pickIn('ui_workflow_variant_effects','Plot type','Each card lists its plots here. Saved ones read a result table from an earlier run; pick it from Saved table.',null,{covers:['*_saved']}),
      card('tables',['baseline_characteristics','significance_audit_table','condition_key'],'Study tables & group key','Press Study tables & group key: participant characteristics, every reported test, or a key of group colours.'),
      card('power',['power_curve'],'Statistical power','Press Statistical power to see power against sample size.'),
    ]},

  {id:'pictures-relationships',group:'figures',title:'Pictures for relationships and distributions',minutes:3,summary:'Scatter plots, correlation matrices, contrasts, histograms and profiles.',
    steps:[
      card('relationships',['regressions','scatter_3d'],'Relationships','Press Relationships: two or three measurements against each other.',{workspace:'functions'}),
      card('matrices',['matrices','rect_matrices','matrix_differences','group_matrix','model_result_matrix','multivariable_regression_matrix'],'Matrices','Press Matrices: correlations, group effects or fitted results as a grid.'),
      pickIn('ui_workflow_variant_matrices','Plot type','Choose among the matrix plots here.'),
      card('contrasts',['correlation_contrast','coefficient_contrast','association_correlations'],'Compare relationships','Press Compare relationships: whether a relationship differs between groups.'),
      card('distributions',['histograms','ridgeline','ecdf'],'Distributions','Press Distributions: histograms, densities or cumulative curves of per-object values.'),
      card('profiles',['radar','marker_pca'],'Measurement profiles','Press Measurement profiles: radar profiles or principal components.'),
    ]},

  {id:'pictures-objects-time',group:'figures',title:'Pictures for markers, time and images',minutes:3,summary:'Proportions, marker overlap, time courses and rhythms, and microscopy images.',
    steps:[
      card('composition',['pie_charts','combo_pies','category_counts'],'Proportions & counts','Press Proportions & counts: pie charts and counts of categories and marker combinations.',{workspace:'functions'}),
      card('overlap',['coloc_upset','coloc_sankey'],'Marker overlap','Press Marker overlap: how often markers occur together.'),
      card('time',['timecourse','cosinor','acrophase_clock'],'Time & rhythm','Press Time & rhythm: changes over time, rhythmic fits and peak phase.'),
      typeIn('ui_functions_search','Images','Image pictures need an analysis processed with images. Type image to find them.','image'),
      {title:'Measure fields from raw images',say:'Use List image commands and recipes to inspect filters and presets. Measure microscopy fields runs the practice data with no inputs. For your own fields, provide a saved imaging project or a sample table with channels and settings.',
        target:'[data-testid=stMain] .pf-function-grid',covers:['PyFLASH.image_actions.commands','PyFLASH.image_actions.measure'],
        note:'These actions require the imaging installation. See Images and locations in Help for the terminal commands and how to read the results.'},
      {title:'Images & locations',say:'Images & locations browses microscopy images, shows representative images and maps object locations. The example has no images, so its form explains what is missing.',
        target:'[data-testid=stMain] .pf-function-grid',covers:['function:images','function:representative_images','function:locations','page:images','fn:target_experiment',
          'fold:function.images','fn:representatives','fn:apply_representatives','PyFLASH.ui.services.get_representative_selections','PyFLASH.ui.services.set_representative_selections'],
        note:'For an analysis with images, Imported images and representative selections holds a table of chosen images and Apply representative selections.'},
    ]},

  {id:'pipelines',group:'figures',title:'Run an analysis pipeline',minutes:3,summary:'Pipelines run a whole analysis and write many figures and tables into one run folder.',
    steps:[
      pickIn('ui_functions_task','Pipelines','Every pipeline card is marked Pipeline. Pick Compare groups to find Group comparison.','Compare groups',{workspace:'functions'}),
      card('group_pipeline',['group_comparison_pipeline'],'Group comparison','Press Group comparison: statistics, effects and figures for every chosen measurement.'),
      look(fnKey('group_comparison_pipeline','run'),'Run pipeline','Fill its inputs, then Run pipeline. It writes a run folder with an overview montage of the main figures.'),
      pickIn('ui_functions_task','Other pipelines','Pick All to see every card again.','All'),
      {title:'Six more pipelines',say:'Dataset overview, Relationships, Adjusted relationships, Linear models, Rhythm analysis and Model exploration work the same way.',
        target:'[data-testid=stMain] .pf-function-grid',covers:['function:data_overview_pipeline','function:correlation_pipeline','function:adjusted_correlation_pipeline',
          'function:linear_model_pipeline','function:rhythm_pipeline','function:iterative_model_sweep']},
      fold('functions.catalogue','Coverage','Open Catalogue coverage to download a list of every plot and pipeline with its inputs.'),
      look('_control_event_9_functions_001','Download the list','Download input and execution coverage saves that list.'),
    ]},

  /* ---------------- export, style and repeat ---------------- */
  {id:'export',group:'finish',title:'Export results',minutes:3,summary:'Save a CSV of measurements, Excel workbooks, or the whole analysis.',
    steps:[
      press('_control_event_8_export_002','Prepare the table','On Export, press Prepare region summary. It runs in the background.',
        {workspace:'export',covers:['PyFLASH.ui.services.export_summary_csv']}),
      summaryReady('Download it','When the file is ready, Download region summary appears below this button.'),
      look('result_script_export_csv','Its script','Download result script saves a script that builds the same table again.',{covers:['result_script_*']}),
      {title:'Excel workbooks',say:'For analyses processed from FLASH folders, tick Summary, Per-object data or Behaviour, set filters and names, and press Export selected workbooks.',
        target:alertWith('Excel'),covers:['ui_export_*','ui_export_include_*','ui_export_exclude_*','ui_export_name_*','ui_export_path','_control_event_8_export_003',
          'fold:export.filters','fold:export.log','PyFLASH.ui.services.export_excel']},
      look('ui_save_analysis','Save the analysis','Analysis file is where to save; Save analysis writes it as a .pkl, with representative image choices, to open again without processing.',
        {covers:['_control_event_8_export_001','PyFLASH.ui.services.save_pickle','PyFLASH.ui.services.save_batch']}),
      fold('tools.export','Export functions','Open Export package reference to read the package\'s export functions.',
        {covers:['ui_*_function_selection','PyFLASH.export.format_summary_for_display','PyFLASH.export.convert_name','PyFLASH.export.convert_raw_name',
          'PyFLASH.export.normalize_marker_name','PyFLASH.export.lookup_description']}),
    ]},

  {id:'house-style',group:'finish',title:'Set the look of every figure',minutes:2,summary:'Change size, resolution and fonts for all new figures, or go back to the defaults.',
    steps:[
      fold('appearance.house','House aesthetic','On Workspace, open House aesthetic.',{workspace:'workspace'}),
      typeIn('ui_house_width','Figure size','Set the width and height of new figures in inches.','4',{covers:['ui_house_height','ui_house_*']}),
      look('ui_house_dpi','Resolution and fonts','Set the resolution, point and line sizes, font sizes, font family and colour map.',
        {covers:['ui_house_font_family','ui_house_matrix_cmap']}),
      press('_control_event_appearance_001','Save','Press Save house aesthetic. New figures and pipelines use it; finished results keep their look.'),
      look('_function_event_house_reset','Back to the defaults','Reset house aesthetic returns to PyFLASH\'s own look.'),
      fold('tools.appearance','Appearance functions','Open Appearance package reference to read the package\'s appearance functions.'),
    ]},

  {id:'package-tools',group:'finish',title:'Package functions and optional features',minutes:2,summary:'Read the help of any package function and check which optional parts are installed.',
    steps:[
      fold('tools.workspace','Other package functions','On Workspace, open Other package functions.',{workspace:'workspace'}),
      pickIn('ui_workspace_function_selection','Pick a function','Choose a function to read its help; some open a small form.',null,
        {covers:['ui_*_function_selection','PyFLASH.stats.bonferroni_correction','PyFLASH.stats.sidak_correction','PyFLASH.stats.cauchy_combination_test',
          'PyFLASH.stats.fisher_z_correlation_difference','PyFLASH.stats.fisher_z_se','PyFLASH.stats.zou_correlation_difference_ci','PyFLASH.stats.get_annotation',
          'PyFLASH.batch.Batch.getImageTable','PyFLASH.dataframe.DataFrameExperiment.getRegionDict']}),
      fold('workspace.dependencies','Optional features','Open Installation and optional features to see what is installed.',
        {covers:['PyFLASH.dependencies.check']}),
      {title:'Installing a feature',say:'When a feature needs a missing package, an Install button appears here and adds it to the Python that runs PyFLASH.',
        target:FOLD('workspace.dependencies'),covers:['_dependency_repair_*_*','PyFLASH.dependencies.repair','PyFLASH.ui.jobs.start_dependency_repair']},
    ]},

  /* ---------------- the assistant (only when it is switched on) ---------------- */
  {id:'assistant-figure',group:'assistant',needs:'ai',external:true,title:'Ask the assistant for a figure',minutes:2,
    summary:'Describe the figure you want in plain words; the assistant runs it on the open data.',
    steps:[
      {title:'The assistant',say:'The assistant sits beside the app. Help explains what it can do.',target:'#pyflash-help'},
      {title:'Open it',say:'Press AI at the edge of the window to open the assistant.',target:()=>document.getElementById('aiify-root')?.shadowRoot?.querySelector('.launcher')||null},
      {title:'Ask',say:'Type what you want, for example: bar plot of Signal Mean Intensity, A against B.',target:()=>document.getElementById('aiify-root')?.shadowRoot?.querySelector('.panel textarea[placeholder]')||null},
      {title:'Send',say:'Press Send. It picks the plot and its inputs, runs it and shows the result with its Python script.',target:()=>[...(document.getElementById('aiify-root')?.shadowRoot?.querySelectorAll('.panel button')||[])].find(b=>/^(Send|Stop)$/.test(b.textContent.trim()))||null},
    ]},
  {id:'assistant-questions',group:'assistant',needs:'ai',external:true,title:'Ask the assistant about your work',minutes:1,
    summary:'Ask what is loaded, which plots fit a question, or whether a run has finished.',
    steps:[
      {title:'Ask a question',say:'Questions such as what is loaded? or which plots show a relationship? only read the app; nothing changes.',target:'#pyflash-help'},
      {title:'Type it here',say:'Type the question and press Send.',target:()=>document.getElementById('aiify-root')?.shadowRoot?.querySelector('.panel textarea[placeholder]')||null},
    ]},
];

/* ---------- install ---------- */
const BEGIN=K('_tutorial_begin')+' button',END=K('_tutorial_end')+' button';
let leaving=null,returnTo=null;
// Begin and end from Explore: Streamlit sends back the values of the controls on screen, so starting
// from a page of plot or folder controls would carry their values into, or out of, the practice copy.
async function enterPractice(){
  if(leaving)await leaving;
  if(returnTo===null)returnTo=here();
  await openView('explore');
  await until(()=>document.querySelector(BEGIN)||document.querySelector(END),30000);
  if(document.querySelector(END)){document.querySelector(END).click();await until(()=>document.querySelector(BEGIN),30000);}
  document.querySelector(BEGIN).click();
  await until(()=>document.querySelector(END),60000);await idle();
}
function leavePractice(){
  leaving=(async()=>{try{await until(()=>document.querySelector(END)||document.querySelector(BEGIN),10000);
    const node=document.querySelector(END);
    if(node){await openView('explore');node.click();await until(()=>document.querySelector(BEGIN),30000);await idle();}
    if(returnTo&&returnTo!==here())await openView(returnTo);}catch{}finally{leaving=null;returnTo=null;}})();
}
async function openView(view){
  if(here()===view){await idle();return;}  // a press may have just moved here; let the page finish drawing
  const link=find(PAGE(view));if(!link)throw new Error('No page link for '+view);
  link.click();await until(()=>here()===view,20000);await wait(300);await idle();
}
function reveal(node){
  const details=node.closest&&node.closest('details');
  if(details&&!details.open){details.querySelector('summary')?.click();return true;}
  return false;
}
function supportButton(id,label,container){
  const button=document.createElement('button');
  button.type='button';
  button.id=id;
  button.textContent=label;
  container.append(button);
  return button;
}
const support=document.createElement('div');
support.className='pyflash-support';
document.body.append(support);
const tutorialButton=supportButton('pyflash-tutorials','Tutorials',support);
const helpButton=supportButton('pyflash-help','Help',support);
const style=document.createElement('style');
style.textContent='.pyflash-support{position:fixed;top:.45rem;right:3.6rem;z-index:999990;display:flex;gap:.35rem}.pyflash-support button{font:inherit;font-size:.85rem;padding:.25rem .8rem;border-radius:.35rem;border:1px solid rgba(128,128,128,.45);background:var(--app-tutorial-surface);color:var(--app-tutorial-text);cursor:pointer}'
  +'.pyflash-support button:hover{border-color:var(--app-tutorial-accent)}'
  +':root{--app-tutorial-primary:#4878A8;--app-tutorial-accent:#d98a17;--app-tutorial-accent-2:#c0392b}';
document.head.append(style);

// A step after a page change or a picture card waits for that page to finish drawing before it is shown.
for(const lesson of LESSONS){
  lesson.steps.forEach((step,index)=>{
    const before=lesson.steps[index-1];
    if(!before||step.workspace||typeof before.action!=='string')return;
    const view=before.action.startsWith('.pf-function-card')?'functions':(/href\$?="([a-z]*)"/.exec(before.action)||[])[1];
    if(view!==undefined&&!lesson.external)step.workspace=view||'explore';
  });
}
const app=window.PyFLASH=window.PyFLASH||{};
app.tutorials=AppTutorials.install({
  lessons:LESSONS,groups:GROUPS,storageKey:'pyflash:tutorials:v1',
  intro:'Each tutorial opens a practice copy of the simulated example (12 subjects), so your own data and saved workspace are not touched. Your session comes back when the tutorial ends.',
  prepare:()=>enterPractice(),
  cleanup:()=>leavePractice(),
  available:item=>item.needs!=='ai'||Boolean(CFG.assistant),
  reveal,
  workspace:view=>openView(view),
  currentWorkspace:here,
  context:{type,pick,tick,choose,openFold,idle,until,value,chosen,checked,K,FN,fnKey,PAGE,demoPath:CFG.demoPath||''},
  tell:message=>console.info(message),
});
tutorialButton.addEventListener('click',()=>app.tutorials.open());
app.manual=AppManual.install({tutorials:app.tutorials,opener:helpButton,title:'PyFLASH help'});
app.fnKey=fnKey;
app.tutorialHelpers={type,pick,tick,choose,openFold,idle,until,K,FN,PAGE};
})();
