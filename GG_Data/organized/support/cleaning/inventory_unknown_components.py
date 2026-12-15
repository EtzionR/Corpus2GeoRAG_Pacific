"""Frozen approved runtime declarations; see source_manifest.json."""

from __future__ import annotations

from .templates_media import mw

def nodes_with_spans(raw):
    """Walk existing AST nodes; use the original cleaner's offset arithmetic."""
    found=[]
    def visit(code,offset,ancestors):
        cursor=offset
        for node in code.nodes:
            literal=str(node);kind=type(node).__name__;end=cursor+len(literal)
            record={'kind':kind,'start':cursor,'end':end,'literal':literal,'ancestor_types':ancestors,'name_exact':'','parameter_keys':[],'parameter_shape':[],'raw_attributes':[]}
            if kind=='Template':
                record['name_exact']=str(node.name)
                record['parameter_keys']=[str(p.name).strip() for p in node.params]
                record['parameter_shape']=[{'key':str(p.name).strip(),'explicit_key':p.showkey,'value_node_kinds':[type(x).__name__ for x in p.value.nodes]} for p in node.params]
            elif kind=='Tag':
                record['name_exact']=str(node.tag)
                record['raw_attributes']=[str(a) for a in node.attributes] if not node.wiki_markup else []
            elif kind=='Wikilink':record['name_exact']=str(node.title).split(':',1)[0] if ':' in str(node.title) else 'ordinary_link'
            elif kind=='Heading':record.update(name_exact=str(node.title),level=node.level)
            found.append(record)
            if kind=='Template':
                visit(node.name,cursor+2,ancestors+['Template'])
                at=cursor+2+len(str(node.name))
                for p in node.params:
                    value=str(p.value);left=at+1+len(str(p))-len(value)
                    found.append({'kind':'ParameterValue','start':left,'end':left+len(value),'literal':value,
                        'ancestor_types':ancestors+['Template'],'name_exact':str(p.name).strip(),'parameter_keys':[], 'parameter_shape':[],'raw_attributes':[]})
                    visit(p.value,left,ancestors+['Template','ParameterValue']);at+=1+len(str(p))
            elif kind=='Tag' and not node.self_closing and node.contents is not None:
                if node.wiki_markup:
                    opening=len(node.wiki_markup)+sum(len(str(a)) for a in node.attributes)+len(node.padding or '')+len(node.wiki_style_separator or '')
                else:opening=1+len(str(node.tag))+sum(len(str(a)) for a in node.attributes)+len(node.padding or '')+1
                if literal[opening:opening+len(str(node.contents))]!=str(node.contents):raise ValueError('Tag offset roundtrip failed')
                visit(node.contents,cursor+opening,ancestors+['Tag:'+str(node.tag)])
            elif kind=='Wikilink':
                visit(node.title,cursor+2,ancestors+['Wikilink'])
                if node.text is not None:visit(node.text,cursor+3+len(str(node.title)),ancestors+['Wikilink'])
            elif kind=='Heading':visit(node.title,cursor+node.level,ancestors+['Heading'])
            elif kind=='ExternalLink' and node.title is not None:
                visit(node.title,cursor+1+len(str(node.url))+(0 if node.suppress_space else 1),ancestors+['ExternalLink'])
            cursor=end
        if cursor!=offset+len(str(code)):raise ValueError('AST offset roundtrip failed')
    visit(mw.parse(raw),0,[])
    return found
