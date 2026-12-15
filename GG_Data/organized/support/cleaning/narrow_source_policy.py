"""Frozen approved runtime declarations; see source_manifest.json."""

from __future__ import annotations

import re

import mwparserfromhell as mw

from .inventory_unknown_components import nodes_with_spans

from .clean_source_text import clean_text

from .filter_source_content import source_intervals, section_path, normal, BACK, RELATED, NOTES, LIST_TEMPLATES, TEMPLATE_TEXT_GROUPS, DISPLAY_STYLES, IMAGE_KEYS, CAPTION_KEYS

from .build_component_policy_packet import NAV, REFS, ARCHIVE, MAINTENANCE, DECORATIVE

LABELS = {1:'body_prose_or_ordinary_list', 2:'article_infobox_content',
 3:'pending_structural_family_or_malformed_source', 4:'general_body_table',
 5:'media_gallery_or_caption', 6:'reference_or_note', 7:'navigation_maintenance_or_metadata',
 8:'references_notes_or_related_section', 9:'coordinate_syntax_geo_preserved', 10:'technical_syntax',11:'infobox_technical_control'}

TABLES = {'officeholder table','officeholder table start','officeholder table end',
 'member','member/start','member/end','aircraft specs','weather box','command structure',
 'succession box','historical populations','airport-dest-list','airport destination list',
 'tree chart','unit awards table','ahnentafel','s-ttl','s-bef','s-aft'}

LISTS = LIST_TEMPLATES | {'ubli','ublist','unordered list','unbulleted indent list',
 'ulist','blist','clist','numbered list','indented plainlist','flatlist','collapsible list'}

MEDIA = {'gallery','multiple image','listen','external media','wide image','plain image with caption'}

NAV_NAMES = {normal(n) for n in NAV} | {'main article','for-multi','for multi','for2',
 'details','seealso','other people','family name hatnote','hatnote','redirect2','portalbar'}

REF_NAMES = {normal(n) for n in REFS | ARCHIVE} | {'r','multiref','efn-ur','efn-la',
 'sfnb','sfnq','sfnmp','snf','sfb','ref','reference page','navsource','nhc'}

MAINT_NAMES = {normal(n) for n in MAINTENANCE} | {'no footnotes','more footnotes',
 'use shortened footnotes','unreferenced section','more citations needed section','engvarb',
 'one source','expand section','better source needed','unreliable source?','rs'}

GEO_FIELDS = re.compile(r'coordinates?|coord|lat(?:itude|d|m|s| deg| min| sec| dir)?|lon(?:gitude|gd|gm|gs|g deg|g min|g sec|g dir)?')

def merged_ranges(mask):
    return [(m.start(),m.end()) for m in re.finditer(b'\x01+',mask)]

def build_view(raw):
    nodes = nodes_with_spans(raw)
    spans, headings = source_intervals(raw)
    templates = [n for n in nodes if n['kind']=='Template']
    infoboxes = [n for n in templates if normal(n['name_exact']).startswith('infobox')]
    tables = [n for n in nodes if n['kind']=='Tag' and normal(n['name_exact'])=='table']
    entries = []
    handler = bytearray(len(raw))
    geo = []

    def add(n, code, priority):
        entries.append((priority,n['start'],n['end'],code))

    def inside_info(n):
        return any(i['start']<=n['start']<n['end']<=i['end'] for i in infoboxes)

    # Article infoboxes retain content, including nested ordinary lists. Example:
    # commands={{ubli|K Company, [[3rd Battalion, 5th Marines|3rd Battalion]]}}
    # keeps the command/list content; rendering of ubli stays separately pending.
    for n in infoboxes:
        add(n,2,1)

    # A literal table containing Infobox ship begin/career/characteristics is the
    # infobox shell, not a general body table. Preserve that evidenced container.
    shells = [t for t in tables if any(t['start']<=i['start']<i['end']<=t['end'] for i in infoboxes)]
    for n in shells:
        add(n,2,1)

    def in_article_info(n):
        return inside_info(n) or any(i['start']<=n['start']<n['end']<=i['end'] for i in shells)

    # General body tables are OUT, even when useful. Real example: Officeholder
    # table / Chuichi Nagumo / term_start=10 April 1941 / term_end=14 July 1942.
    # The same kind of displayed data in an article infobox remains policy-IN.
    for n in tables:
        if n not in shells and not in_article_info(n): add(n,4,3)
    for n in templates:
        name = normal(re.sub(r'<!--[\s\S]*?-->','',n['name_exact']))
        if (name in TABLES or name.startswith(('election box ','cfb yearly record '))) and not in_article_info(n):
            add(n,4,3)

    # Media captions and galleries are OUT for this first scope. For example,
    # [[File:Aircraft.jpg|thumb|May 1942]] contributes no text; raw is retained.
    # This also covers image/caption fields inside the article infobox.
    for n in nodes:
        if (n['kind']=='Wikilink' and normal(n['name_exact']) in {'file','image'}) or (n['kind']=='Tag' and normal(n['name_exact'])=='gallery'):
            add(n,5,4)
        if n['kind']=='Template' and normal(n['name_exact']) in MEDIA: add(n,5,4)
        if n['kind']=='ParameterValue' and in_article_info(n):
            key = normal(n['name_exact'])
            # Infobox formatting is OUT in both policy and cleaned text:
            # style=color: red -> nothing. The direct ship characteristics field
            # class=Fletcher-class destroyer is content, so that exact role stays.
            ship_class = key=='class' and any(normal(i['name_exact'])=='infobox ship/characteristics' and n['ancestor_types']==i['ancestor_types']+['Template'] and i['start']<=n['start']<n['end']<=i['end'] for i in infoboxes)
            if key in DISPLAY_STYLES | {'sort','sortkey','sort key','nolink','officeholder sort'} and not ship_class:
                add(n,11,4)
            if key in IMAGE_KEYS | CAPTION_KEYS or re.fullmatch(r'(?:image|logo|caption|image caption|map caption|image alt|alt)(?: \d+|\d*)',key) or key.startswith(('image size','image width')):
                add(n,5,4)
            if GEO_FIELDS.fullmatch(key):
                add(n,9,5)
                geo.append(dict(kind='infobox_coordinate_field',start=n['start'],end=n['end'],name=n['name_exact'],raw=raw[n['start']:n['end']],parameters=[]))

    # Notes/references are OUT regardless of their prose. Real example:
    # {{#tag:ref|[[Sentai]]s were air groups with several flying squadrons...}}
    # is removed as a reference component; no sentence-by-sentence judgment occurs.
    for a,b,role,detail in spans:
        n = {'start':a,'end':b}
        if role in {'citation','reference_note'}: add(n,6,5)
        elif role in {'navigation','page_control','category_metadata','comment','url'}: add(n,7,5)
        elif role in {'caption','media_review','gallery_review','image_field','image_field_review','image_filename','image_option'}: add(n,5,4)
        elif role in {'parameter_key','template_control','hidden_link_target','tag_markup'}: add(n,10,4)
        elif role=='unparsed_markup': add(n,3,2)
        elif role=='unknown_template': handler[a:b] = b'\1'*(b-a)

    # Known navigation, citation and maintenance families are OUT structurally.
    # {{Refimprove|date=January 2009}} -> nothing; its date is editorial metadata.
    # Unknown family names are never automatically treated as these families.
    for n in templates:
        name = normal(n['name_exact'])
        if name in REF_NAMES or re.fullmatch(r'#tag:\s*(?:ref|references)',name): add(n,6,5)
        elif name in NAV_NAMES or name.startswith(('campaignbox ','navbox','sidebar')): add(n,7,5)
        elif name in MAINT_NAMES or name in {normal(x) for x in DECORATIVE}: add(n,7,5)

    # Coordinates are OUT of textual NER but kept as structured source evidence.
    # {{Coord|17|07|00|S|122|15|20|E|display=title}} retains all supplied values,
    # the exact raw component and page/revision offsets. No geometry is invented.
    for n in templates:
        name = normal(n['name_exact'])
        if name=='coord' or name.startswith(('location map','osm location map','mapframe')):
            parsed = mw.parse(n['literal']).filter_templates(recursive=False)[0]
            geo.append(dict(kind='coordinate_or_map_template',start=n['start'],end=n['end'],name=n['name_exact'],raw=n['literal'],parameters=[dict(key=str(p.name),value=str(p.value),explicit_key=p.showkey) for p in parsed.params]))
            if name=='coord': add(n,9,5)
            elif not in_article_info(n): add(n,5,4)

    # Inline body templates stay IN, but only verified family-specific display
    # handlers produce text. Example: The {{USS|Hornet|CV-8|2}} sailed. ->
    # The Hornet sailed. Language codes and ship mode/link controls are omitted.
    # Unknown {{NewFamily|safe|secret=garbage}} is preserved in evidence, with
    # NEEDS_HANDLER and no invented "safe garbage" expansion in cleaned text.
    # Standalone unknown components get one family/context decision queue instead
    # of being silently declared body text or discarded by their name.
    for n in templates:
        name = normal(n['name_exact'])
        left = raw.rfind('\n',0,n['start'])+1
        right = raw.find('\n',n['end'])
        if right<0: right=len(raw)
        outside = raw[left:n['start']]+raw[n['end']:right]
        visible = mw.parse(outside).strip_code().strip(" *#:;'=\t")
        inline = bool(re.search(r'[^\W\d_]',visible))
        if not in_article_info(n) and not inline and name not in LISTS | set(TEMPLATE_TEXT_GROUPS):
            add(n,3,2)

    # Entire back-matter/notes sections are OUT. "==Notes== ..." is removed
    # until the next heading of the applicable section path, including child refs.
    boundaries = [h[0] for h in headings]+[len(raw)]
    for i,(a,_,_) in enumerate(headings):
        if {normal(s) for s in section_path(headings,a)} & (BACK|RELATED|NOTES):
            entries.append((6,a,boundaries[i+1],8))

    codes = bytearray(b'\1')*len(raw)
    for _,a,b,code in sorted(entries):
        codes[a:b] = bytes([code])*(b-a)

    # Reuse the tested cleaner; hide excluded content and unknown expansions.
    # [[Tokyo|the capital]] -> the capital; <ref>...</ref> -> nothing.
    # Do not mask known template syntax before parsing: the ship handler needs
    # its family/mode fields to select the documented visible surface.
    hidden = bytearray(1 if c in {3,4,5,6,7,8,9,11} or h else 0 for c,h in zip(codes,handler))
    cleaned = clean_text(raw,merged_ranges(hidden))
    uncertain = bytearray(len(raw))
    for a,b in cleaned.review_spans: uncertain[a:b]=b'\1'*(b-a)
    chars=[]; origins=[]
    for ch,(a,b) in zip(cleaned.text,cleaned.origins):
        if a==b:
            keep = a<len(raw) and codes[a] in {1,2,10} and not handler[a]
        else:
            keep = not any(uncertain[a:b]) and not any(hidden[a:b])
        if keep: chars.append(ch);origins.append((a,b))
    return dict(raw=raw,codes=codes,handler=handler,nodes=templates,geo=geo,
        cleaned_text=''.join(chars),origins=origins)

def classify(view,left,right):
    if not 0<=left<right<=len(view['raw']): raise ValueError('Invalid verified-source interval')
    values = set(view['codes'][left:right])
    if values <= {1,2}: return 'IN',LABELS[2 if 2 in values else 1]
    if values <= {1,2,10} and values & {1,2}: return 'IN','body_with_syntax_requires_surface_mapping'
    if values=={3}: return 'PENDING',LABELS[3]
    if values and values <= {4,5,6,7,8,9,10,11}: return 'OUT',LABELS[max(values)]
    return 'PENDING','crosses_policy_component_boundary'

def origin_segments(origins):
    """Losslessly compress consecutive one-character origins; shared spans stay exact."""
    result=[];i=0
    while i<len(origins):
        a,b=origins[i];j=i+1
        if b==a+1:
            while j<len(origins) and origins[j]==(a+j-i,a+j-i+1):j+=1
            mode='linear';end=a+j-i
        else:
            while j<len(origins) and origins[j]==(a,b):j+=1
            mode='shared';end=b
        result.append([i,j,a,end,mode]);i=j
    return result
