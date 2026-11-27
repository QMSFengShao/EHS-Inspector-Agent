/* No-dependency ZIP (stored entries, ZIP32, UTF-8 file names).
   Designed for up to eight <=8 MB site photos and a JSON manifest.
   All bytes stay in the browser; no server upload takes place. */
'use strict';
window.EHSOfflineZip=(()=>{
  const encoder=new TextEncoder();
  const lookup=new Uint32Array(256);
  for(let n=0;n<256;n++){let c=n;for(let b=0;b<8;b++)c=(c&1)?0xEDB88320^(c>>>1):c>>>1;lookup[n]=c>>>0;}
  const crc32=bytes=>{let crc=0xffffffff;for(const byte of bytes)crc=lookup[(crc^byte)&255]^(crc>>>8);return(crc^0xffffffff)>>>0;};
  function stamp(){
    const d=new Date();
    const year=Math.max(1980,d.getFullYear());
    return {date:((year-1980)<<9)|((d.getMonth()+1)<<5)|d.getDate(),
      time:(d.getHours()<<11)|(d.getMinutes()<<5)|Math.floor(d.getSeconds()/2)};
  }
  function localHeader(name,crc,size,t){
    const buf=new ArrayBuffer(30+name.length),v=new DataView(buf),a=new Uint8Array(buf);
    v.setUint32(0,0x04034b50,true);v.setUint16(4,20,true);
    v.setUint16(6,0x0800,true);v.setUint16(8,0,true);
    v.setUint16(10,t.time,true);v.setUint16(12,t.date,true);
    v.setUint32(14,crc,true);v.setUint32(18,size,true);v.setUint32(22,size,true);
    v.setUint16(26,name.length,true);v.setUint16(28,0,true);a.set(name,30);
    return a;
  }
  function centralHeader(name,crc,size,offset,t){
    const buf=new ArrayBuffer(46+name.length),v=new DataView(buf),a=new Uint8Array(buf);
    v.setUint32(0,0x02014b50,true);v.setUint16(4,20,true);v.setUint16(6,20,true);
    v.setUint16(8,0x0800,true);v.setUint16(10,0,true);
    v.setUint16(12,t.time,true);v.setUint16(14,t.date,true);
    v.setUint32(16,crc,true);v.setUint32(20,size,true);v.setUint32(24,size,true);
    v.setUint16(28,name.length,true);v.setUint16(30,0,true);v.setUint16(32,0,true);
    v.setUint16(34,0,true);v.setUint16(36,0,true);v.setUint32(38,0,true);
    v.setUint32(42,offset,true);a.set(name,46);
    return a;
  }
  function endRecord(entries,centralSize,centralOffset){
    const buf=new ArrayBuffer(22),v=new DataView(buf);
    v.setUint32(0,0x06054b50,true);
    v.setUint16(8,entries,true);v.setUint16(10,entries,true);
    v.setUint32(12,centralSize,true);v.setUint32(16,centralOffset,true);
    return buf;
  }
  async function create(entries,{officePackage=false,reportBundle=false}={}){
    if(reportBundle&&(officePackage||!Array.isArray(entries)||entries.length!==2||!entries.some(x=>/\.docx$/i.test(x.name))||!entries.some(x=>/\.json$/i.test(x.name))))throw Error('多格式下载包必须包含独立 DOCX 和 JSON');
    if(!Array.isArray(entries)||entries.length>384)throw new Error('ZIP 文件数量超过上限（384）');
    const parts=[],central=[],t=stamp(),names=new Set();let offset=0,centralSize=0;
    for(const entry of entries){
      const originalName=String(entry.name||'file');
      // Only the known Office package paths may retain directory separators.
      if(officePackage&&!/^(?:\[Content_Types\]\.xml|_rels\/\.rels|word\/(?:document\.xml|styles\.xml|_rels\/document\.xml\.rels|media\/image[1-9]\d*\.jpg))$/.test(originalName))throw Error('无效的 DOCX 内部路径');
      const filename=officePackage?originalName:originalName.replace(/[/\\]/g,'_').slice(0,160);
      if(names.has(filename))throw new Error('ZIP 中存在重复文件名：'+filename);names.add(filename);
      const name=encoder.encode(filename);
      const data=entry.data instanceof Blob ? (reportBundle?entry.data:new Uint8Array(await entry.data.arrayBuffer()))
        : typeof entry.data==='string' ? encoder.encode(entry.data)
        : entry.data instanceof Uint8Array ? entry.data : null;
      if(!data)throw new TypeError('Invalid ZIP entry data');
      const length=data instanceof Blob?data.size:data.byteLength;
      if(length>(reportBundle?220:100)*1024*1024||offset+length>256*1024*1024)
        throw new Error('Archive exceeds the supported size');
      let crc;
      if(data instanceof Blob){
        let current=0xffffffff;
        // Read bounded chunks so a large Base64 JSON is not copied wholesale.
        for(let pos=0;pos<data.size;pos+=1024*1024){
          const chunk=new Uint8Array(await data.slice(pos,pos+1024*1024).arrayBuffer());
          for(const byte of chunk)current=lookup[(current^byte)&255]^(current>>>8);
        }
        crc=(current^0xffffffff)>>>0;
      }else crc=crc32(data);
      const head=localHeader(name,crc,length,t);
      parts.push(head,data);
      const entryCentral=centralHeader(name,crc,length,offset,t);
      central.push(entryCentral);centralSize+=entryCentral.byteLength;
      offset+=head.byteLength+length;
    }
    return new Blob([...parts,...central,endRecord(entries.length,centralSize,offset)],
      {type:'application/zip'});
  }
  return Object.freeze({create});
})();

// A small native Office Open XML writer. No external assets, macros, links,
// browser uploads or server changes. Every image part lives inside the DOCX.
window.EHSInspectionDocx=(()=>{
  const W='http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const R='http://schemas.openxmlformats.org/officeDocument/2006/relationships';
  const P='http://schemas.openxmlformats.org/package/2006/relationships';
  const A='http://schemas.openxmlformats.org/drawingml/2006/main';
  const WP='http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing';
  const PIC='http://schemas.openxmlformats.org/drawingml/2006/picture';
  const XML='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
  const mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document';
  const esc=value=>String(value??'').replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g,'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
  function color(value){
    const s=String(value||'').trim(),hex=/^#([0-9a-f]{6})$/i.exec(s),rgb=/^rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)$/i.exec(s);
    if(hex)return hex[1].toUpperCase();
    if(rgb&&rgb.slice(1).every(x=>Number(x)<=255))return rgb.slice(1).map(x=>Number(x).toString(16).padStart(2,'0')).join('').toUpperCase();
    return '';
  }
  function run(value,format={}){
    const c=color(format.color),bg=color(format.background);
    const props=(format.bold?'<w:b/>':'')+(format.italic?'<w:i/>':'')+(format.strike?'<w:strike/>':'')+
      (c?'<w:color w:val="'+c+'"/>':'')+(format.underline?'<w:u w:val="single"/>':'')+(bg?'<w:shd w:val="clear" w:color="auto" w:fill="'+bg+'"/>':'');
    return '<w:r>'+(props?'<w:rPr>'+props+'</w:rPr>':'')+String(value??'').split(/\r\n|\n|\r/).map((line,i)=>(i?'<w:br/>':'')+'<w:t xml:space="preserve">'+esc(line)+'</w:t>').join('')+'</w:r>';
  }
  function paragraph(block){
    const style=['Title','Heading1','Heading2','Caption'].includes(block.style)?block.style:'Normal';
    const pp='<w:pPr><w:pStyle w:val="'+style+'"/>'+(block.center?'<w:jc w:val="center"/>':'')+'</w:pPr>';
    return '<w:p>'+pp+(Array.isArray(block.runs)?block.runs.map(x=>run(x.text,x)).join(''):run(block.text))+'</w:p>';
  }
  function table(block){
    const headers=block.headers||[],cols=headers.length;
    if(!cols)return '';
    const row=(values,head)=>'<w:tr>'+(head?'<w:trPr><w:tblHeader/></w:trPr>':'')+
      values.map(v=>'<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/>'+(head?'<w:shd w:val="clear" w:fill="EAF3EF"/>':'')+'</w:tcPr><w:p><w:pPr><w:spacing w:after="80"/></w:pPr>'+run(v,{bold:head})+'</w:p></w:tc>').join('')+'</w:tr>';
    return '<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>'+['top','left','bottom','right','insideH','insideV'].map(k=>'<w:'+k+' w:val="single" w:sz="4" w:color="B7C8BF"/>').join('')+'</w:tblBorders><w:tblLayout w:type="autofit"/></w:tblPr><w:tblGrid>'+headers.map(()=>'<w:gridCol w:w="'+Math.floor(9000/cols)+'"/>').join('')+'</w:tblGrid>'+row(headers,true)+(block.rows||[]).map(v=>row(v,false)).join('')+'</w:tbl><w:p/>';
  }
  function drawing(block,id){
    const ratio=block.width/block.height,inch=914400;
    let cx=Math.min(6.05*inch,block.width/120*inch),cy=cx/ratio;
    if(cy>5.8*inch){cy=5.8*inch;cx=cy*ratio;}
    cx=Math.max(1,Math.round(cx));cy=Math.max(1,Math.round(cy));
    const name=esc(block.name||'现场照片'),rid='rIdImage'+id;
    return '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="'+cx+'" cy="'+cy+'"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="'+id+'" name="'+name+'" descr="'+name+'"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="'+PIC+'"><pic:pic><pic:nvPicPr><pic:cNvPr id="'+id+'" name="'+name+'"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="'+rid+'"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="'+cx+'" cy="'+cy+'"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>';
  }
  async function create(blocks){
    const entries=[],images=new Map(),rels=['<Relationship Id="rIdStyles" Type="'+R+'/styles" Target="styles.xml"/>'],body=[];
    let id=0;
    for(const block of blocks){
      if(block.type==='image'){
        if(!(block.blob instanceof Blob)||block.blob.type!=='image/jpeg'||!(block.width>0&&block.height>0))throw Error('无效的 Word 图片');
        id++;const name='image'+id+'.jpg',rid='rIdImage'+id;
        entries.push({name:'word/media/'+name,data:block.blob});
        rels.push('<Relationship Id="'+rid+'" Type="'+R+'/image" Target="media/'+name+'"/>');
        images.set(rid,{blob:block.blob,name:block.name});body.push(drawing(block,id));
      }else if(block.type==='table')body.push(table(block));
      else body.push(paragraph(block));
    }
    const style=(key,label,size,bold,heading)=>'<w:style w:type="paragraph" w:styleId="'+key+'"'+(key==='Normal'?' w:default="1"':'')+'><w:name w:val="'+label+'"/>'+(key==='Normal'?'':'<w:basedOn w:val="Normal"/>')+'<w:pPr>'+(heading?'<w:keepNext/><w:keepLines/>':'')+'<w:spacing w:before="'+(heading?180:0)+'" w:after="120" w:line="300" w:lineRule="auto"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="'+(heading?'黑体':'宋体')+'"/>'+(bold?'<w:b/>':'')+'<w:color w:val="'+(heading?'164842':'2A3437')+'"/><w:sz w:val="'+size+'"/><w:szCs w:val="'+size+'"/></w:rPr></w:style>';
    const styles=XML+'<w:styles xmlns:w="'+W+'"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="宋体"/><w:sz w:val="21"/></w:rPr></w:rPrDefault></w:docDefaults>'+
      style('Normal','Normal',21,false,false)+style('Title','Title',36,true,true)+style('Heading1','heading 1',28,true,true)+style('Heading2','heading 2',24,true,true)+style('Caption','Caption',18,false,false)+'</w:styles>';
    const document=XML+'<w:document xmlns:w="'+W+'" xmlns:r="'+R+'" xmlns:a="'+A+'" xmlns:wp="'+WP+'" xmlns:pic="'+PIC+'"><w:body>'+body.join('')+'<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1417" w:right="1134" w:bottom="1134" w:left="1588" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>';
    entries.push(
      {name:'[Content_Types].xml',data:XML+'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="jpg" ContentType="image/jpeg"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>'},
      {name:'_rels/.rels',data:XML+'<Relationships xmlns="'+P+'"><Relationship Id="rId1" Type="'+R+'/officeDocument" Target="word/document.xml"/></Relationships>'},
      {name:'word/document.xml',data:document},{name:'word/styles.xml',data:styles},
      {name:'word/_rels/document.xml.rels',data:XML+'<Relationships xmlns="'+P+'">'+rels.join('')+'</Relationships>'}
    );
    const zip=await EHSOfflineZip.create(entries,{officePackage:true});
    const file=new Blob([zip],{type:mime});
    if(file.size>32*1024*1024)throw Error('Word 报告超过 32 MB 预览上限，请分批下载或选择 ZIP。');
    return {file,images};
  }
  return Object.freeze({create});
})();

// Export the exact bytes reviewed in a native modal dialog. Never load external
// document resources or reinterpret user-provided XML/HTML as active markup.
window.EHSExportPreview=(()=>{
  const W='http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const MAX_XML=16*1024*1024;
  const make=(tag,cls='',value)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(value!==undefined)e.textContent=String(value);return e;};
  const size=n=>n<1024?n+' B':n<1024*1024?(n/1024).toFixed(1)+' KB':(n/1024/1024).toFixed(1)+' MB';
  const own=(n,tag)=>Array.from(n?.children||[]).find(x=>x.namespaceURI===W&&x.localName===tag);
  const val=(n,key='val')=>n?.getAttributeNS(W,key)||'';
  const enabled=n=>!!n&&!['0','false','off'].includes(val(n).toLowerCase());
  async function docxXML(file){
    if(file.size>32*1024*1024)throw Error('Word 文件超过当前预览容量限制');
    const bytes=new Uint8Array(await file.arrayBuffer()),view=new DataView(bytes.buffer),n=bytes.length;
    if(n<22)throw Error('无效的 DOCX 文件');
    let end=-1;
    for(let p=n-22;p>=Math.max(0,n-65557);p--){
      if(view.getUint32(p,true)===0x06054b50&&p+22+view.getUint16(p+20,true)===n){end=p;break;}
    }
    if(end<0||view.getUint16(end+4,true)||view.getUint16(end+6,true))throw Error('无法识别标准 DOCX 容器');
    const count=view.getUint16(end+10,true),start=view.getUint32(end+16,true),length=view.getUint32(end+12,true);
    if(!count||count>4096||start+length>end)throw Error('DOCX 文件目录无效');
    const entries=new Map(),decoder=new TextDecoder();
    let p=start;
    for(let i=0;i<count;i++){
      if(p+46>start+length||view.getUint32(p,true)!==0x02014b50)throw Error('DOCX 文件目录损坏');
      const nl=view.getUint16(p+28,true),extra=view.getUint16(p+30,true),comment=view.getUint16(p+32,true),next=p+46+nl+extra+comment;
      if(next>start+length)throw Error('DOCX 文件目录损坏');
      const name=decoder.decode(bytes.subarray(p+46,p+46+nl));
      if(entries.has(name))throw Error('DOCX 包内文件重复');
      entries.set(name,{flags:view.getUint16(p+8,true),method:view.getUint16(p+10,true),compressed:view.getUint32(p+20,true),uncompressed:view.getUint32(p+24,true),offset:view.getUint32(p+42,true)});
      p=next;
    }
    if(!entries.has('[Content_Types].xml')||!entries.has('_rels/.rels')||!entries.has('word/document.xml'))throw Error('文件不是独立的标准 Word DOCX');
    const part=entries.get('word/document.xml'),o=part.offset;
    if(part.flags&1||part.uncompressed>MAX_XML||o+30>start||view.getUint32(o,true)!==0x04034b50)throw Error('Word 正文格式不支持预览');
    const dataStart=o+30+view.getUint16(o+26,true)+view.getUint16(o+28,true),dataEnd=dataStart+part.compressed;
    if(dataEnd>start)throw Error('Word 正文数据不完整');
    const compressed=bytes.subarray(dataStart,dataEnd);
    let data;
    if(part.method===0)data=compressed;
    else if(part.method===8&&typeof DecompressionStream==='function'){
      const reader=new Blob([compressed]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
      const chunks=[];let total=0;
      try{
        while(true){const r=await reader.read();if(r.done)break;total+=r.value.byteLength;if(total>MAX_XML||total>part.uncompressed){await reader.cancel();throw Error('Word 正文超过预览容量限制');}chunks.push(r.value);}
      }finally{reader.releaseLock();}
      data=new Uint8Array(total);let offset=0;for(const c of chunks){data.set(c,offset);offset+=c.length;}
    }else throw Error('当前浏览器不支持 Word 正文解压预览，请使用新版 Edge 或 Chrome');
    if(data.byteLength!==part.uncompressed)throw Error('Word 正文长度校验失败');
    const xml=decoder.decode(data);
    if(/<!DOCTYPE|<!ENTITY/i.test(xml))throw Error('Word 正文包含不支持的 XML 声明');
    const parsed=new DOMParser().parseFromString(xml,'application/xml');
    const doc=parsed.documentElement,body=own(doc,'body');
    if(parsed.getElementsByTagName('parsererror').length||doc.namespaceURI!==W||!body)throw Error('Word 正文解析失败');
    return body;
  }
  function docxRun(source,host,imageParts){
    for(const child of source.children){
      if(child.namespaceURI!==W)continue;
      if(child.localName==='r'){
        const r=make('span'),props=own(child,'rPr');
        if(enabled(own(props,'b')))r.classList.add('export-doc-bold');
        if(enabled(own(props,'i')))r.classList.add('export-doc-italic');
        if(own(props,'u')&&val(own(props,'u'))!=='none')r.classList.add('export-doc-underline');
        if(enabled(own(props,'strike')))r.classList.add('export-doc-strike');
        const color=val(own(props,'color')),background=val(own(props,'shd'),'fill');
        if(/^[0-9a-f]{6}$/i.test(color))r.style.color='#'+color;
        if(/^[0-9a-f]{6}$/i.test(background))r.style.backgroundColor='#'+background;
        for(const t of child.children){
          if(t.namespaceURI!==W)continue;
          if(t.localName==='t')r.append(document.createTextNode(t.textContent));
          else if(t.localName==='tab')r.append(document.createTextNode('\u00a0\u00a0\u00a0\u00a0'));
          else if(t.localName==='br'||t.localName==='cr')r.append(make('br'));
          else if(t.localName==='drawing'||t.localName==='pict'){
            const blip=t.getElementsByTagNameNS('http://schemas.openxmlformats.org/drawingml/2006/main','blip')[0];
            const rid=blip?.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships','embed');
            const image=imageParts?.get(rid);
            if(image?.blob instanceof Blob&&image.blob.type==='image/jpeg'){
              const img=make('img','export-doc-image');img.alt=image.name||'文档内嵌图片';
              const url=URL.createObjectURL(image.blob);img.onload=img.onerror=()=>URL.revokeObjectURL(url);img.src=url;r.append(img);
            }else r.append(make('span','export-doc-placeholder','[图片对象，请在 Word 中查看]'));
          }
        }
        host.append(r);
      }else if(['hyperlink','smartTag','ins','sdt','sdtContent','fldSimple'].includes(child.localName))docxRun(child,host,imageParts);
    }
  }
  function docxBlocks(source,host,depth=0,imageParts=null){
    if(depth>16)throw Error('Word 文档结构过深');
    for(const child of source.children){
      if(child.namespaceURI!==W)continue;
      if(child.localName==='p'){
        const props=own(child,'pPr'),style=val(own(props,'pStyle')),align=val(own(props,'jc'));
        const p=make(style==='Title'?'h2':/^Heading1$/.test(style)?'h3':/^Heading[2-9]$/.test(style)?'h4':'p');
        if(style==='Title')p.classList.add('export-doc-title');
        if(['center','right','both'].includes(align))p.classList.add('export-doc-align-'+align);
        docxRun(child,p,imageParts);
        if(!p.textContent&&!p.querySelector('br,img'))p.append(make('br'));
        host.append(p);
      }else if(child.localName==='tbl'){
        const wrap=make('div','export-doc-table-wrap'),table=make('table','export-doc-table');
        const rows=Array.from(child.children).filter(x=>x.namespaceURI===W&&x.localName==='tr');
        rows.forEach((row,index)=>{
          const tr=make('tr'),header=enabled(own(own(row,'trPr'),'tblHeader'))||index===0;
          for(const cell of Array.from(row.children).filter(x=>x.namespaceURI===W&&x.localName==='tc')){
            const td=make(header?'th':'td'),span=Number(val(own(own(cell,'tcPr'),'gridSpan')));
            if(Number.isInteger(span)&&span>1&&span<64)td.colSpan=span;
            docxBlocks(cell,td,depth+1,imageParts);tr.append(td);
          }
          table.append(tr);
        });
        wrap.append(table);host.append(wrap);
      }else if(child.localName==='sdt'||child.localName==='sdtContent')docxBlocks(child,host,depth+1,imageParts);
    }
  }
  async function renderExportFile(target,{file,name,kind,imageParts=null,previewText=null}){
    if(kind==='word'){
      if(!/\.docx$/i.test(name))throw Error('Word 导出文件扩展名不是 DOCX');
      const xml=await docxXML(file),paper=make('article','export-doc-paper');
      docxBlocks(xml,paper,0,imageParts);
      if(!paper.textContent.trim())throw Error('Word 正文为空，无法确认导出');
      target.append(paper);
    }else target.append(make('pre','export-preview-json',previewText===null?await file.text():previewText));
  }
  async function download({file,name,kind,note='',manifestText='',entries=[],imageParts=null,previewText=null,files=[]}){
    if(!(file instanceof Blob))throw Error('导出文件无效');
    if(document.querySelector('dialog.ehs-export-preview[open]'))throw Error('请先关闭当前导出预览');
    const body=make('div','export-preview-scroll');
    if(kind==='bundle'){
      if(!Array.isArray(files)||files.length!==2)throw Error('无效的多格式预览');
      const tabs=make('div','export-preview-tabs'),panels=[];
      tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','切换文件预览');
      body.append(tabs);
      const select=i=>panels.forEach((x,j)=>{
        x.panel.hidden=j!==i;x.button.setAttribute('aria-selected',String(j===i));x.button.tabIndex=j===i?0:-1;
      });
      for(const [i,part] of files.entries()){
        const button=make('button','export-preview-tab',part.kind==='word'?'Word DOCX':'JSON');button.type='button';button.id='ehsExportTab'+i;button.setAttribute('role','tab');button.setAttribute('aria-controls','ehsExportPanel'+i);
        const panel=make('section','export-preview-tab-panel');panel.id='ehsExportPanel'+i;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',button.id);
        panel.append(make('p','export-preview-part-note',part.name+' · '+size(part.file.size)+(part.note?' · '+part.note:'')));
        await renderExportFile(panel,part);
        panels.push({button,panel});tabs.append(button);body.append(panel);
        button.addEventListener('click',()=>select(i));
        button.addEventListener('keydown',event=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();const next=event.key==='Home'?0:event.key==='End'?files.length-1:(i+(event.key==='ArrowLeft'?-1:1)+files.length)%files.length;select(next);panels[next].button.focus();}});
      }
      select(0);
    }else if(kind==='word')await renderExportFile(body,{file,name,kind,imageParts});
    else if(kind==='zip'){
      const summary=make('div','export-preview-archive');
      summary.append(make('h3','','归档文件清单（'+entries.length+' 项）'));
      const list=make('div','export-preview-file-list');
      for(const entry of entries){
        const path=String(entry.name||'file').replace(/[/\\]/g,'_').slice(0,160),bytes=entry.data instanceof Blob?entry.data.size:typeof entry.data==='string'?new TextEncoder().encode(entry.data).byteLength:entry.data?.byteLength||0;
        const row=make('div','export-preview-file-row');row.append(make('span','',path),make('small','',size(bytes)));list.append(row);
      }
      summary.append(list);body.append(summary);
      const details=make('details','export-preview-manifest');details.open=true;
      details.append(make('summary','','审核记录 JSON（完整清单）'),make('pre','export-preview-json',manifestText));body.append(details);
    }else{
      await renderExportFile(body,{file,name,kind,previewText});
    }
    const dialog=make('dialog','ehs-export-preview');dialog.setAttribute('aria-labelledby','ehsExportPreviewTitle');
    const head=make('header','export-preview-header'),heading=make('div','export-preview-heading');
    const title=make('h2','',kind==='word'?'Word 文档导出预览':kind==='bundle'?'多格式下载预览':kind==='zip'?'证据归档导出预览':'JSON 导出预览');title.id='ehsExportPreviewTitle';
    const metadata=make('div','export-preview-file-meta',name+' · '+size(file.size));
    heading.append(title,metadata);
    const close=make('button','export-preview-close','×');close.type='button';close.title='关闭预览';close.setAttribute('aria-label','关闭导出预览');head.append(heading,close);
    const explanation=make('p','export-preview-explanation',note||(kind==='word'?'以下正文和表格直接读取自即将下载的 DOCX；分页、字体和精确排版以桌面版 Word 为准。':kind==='zip'?'此 ZIP 为证据归档，不是 Word 文件。请核对文件清单与审核记录；原件保持独立、未经转换。':'以下为即将下载的完整 JSON 内容。确认后导出，取消可返回修改。'));
    const foot=make('footer','export-preview-footer'),cancel=make('button','export-preview-cancel','返回修改'),confirm=make('button','export-preview-confirm','确认下载 '+(kind==='word'?'DOCX':kind==='zip'||kind==='bundle'?'ZIP':'JSON'));
    cancel.type=confirm.type='button';cancel.autofocus=true;
    foot.append(cancel,confirm);dialog.append(head,explanation,body,foot);
    const previous=document.activeElement;
    document.body.append(dialog);
    return new Promise((resolve,reject)=>{
      let finished=false;
      const finish=(accepted,error)=>{
        if(finished)return;finished=true;
        if(dialog.open)dialog.close();dialog.remove();
        if(previous?.isConnected)previous.focus({preventScroll:true});
        if(error)reject(error);else resolve(accepted);
      };
      close.addEventListener('click',()=>finish(false));
      cancel.addEventListener('click',()=>finish(false));
      dialog.addEventListener('cancel',e=>{e.preventDefault();finish(false);});
      dialog.addEventListener('close',()=>finish(false));
      confirm.addEventListener('click',()=>{
        try{
          const url=URL.createObjectURL(file),anchor=make('a');anchor.href=url;anchor.download=name;
          document.body.append(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
          finish(true);
        }catch(error){finish(false,error);}
      });
      try{dialog.showModal();cancel.focus();}catch(error){finish(false,error);}
    });
  }
  return Object.freeze({download});
})();
