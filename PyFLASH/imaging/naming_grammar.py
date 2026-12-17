"""FLASH schema 1 filename rules. Evaluate all suggestions before changing the project."""
import re
import regex

FIELDS=("Animal","Hemisphere","Region","Condition")


def text(value):
    if not isinstance(value,str) or not value.strip() or len(value)>512:
        raise ValueError("Enter a nonempty label or pattern of at most 512 characters.")
    return value


def compile_pattern(raw):
    raw=text(raw)
    source=re.sub(r"\\Q(.*?)\\E",lambda m:re.escape(m[1]),raw)
    if re.search(r"\\[1-9]|\\[kg]<|\(\?(?:P=|>|R|[0-9]|&|\()|\([^()]*[+*?|{][^()]*\)[+*?{]",source):
        raise ValueError(f"Unsupported or unsafe pattern: {raw}")
    counts=re.findall(r"\{(\d+)|(?<=,)(\d+)\}",source)
    if any(int(n)>4096 for pair in counts for n in pair if n):
        raise ValueError("Repeat counts cannot exceed the filename limit.")
    try:
        return regex.compile(source)
    except (regex.error,OverflowError,RecursionError) as exc:
        raise ValueError(f"Invalid pattern {raw}: {exc}") from exc


def validate(doc):
    if not isinstance(doc,dict) or set(doc)-{"name","fields","schemaVersion"}:
        raise ValueError("Choose a FLASH naming grammar.")
    if type(doc.get("schemaVersion",0)) is not int or doc.get("schemaVersion",0) not in (0,1):
        raise ValueError("Unsupported FLASH grammar version.")
    text(doc.get("name"))
    fields=doc.get("fields")
    if not isinstance(fields,list) or not 1<=len(fields)<=64:
        raise ValueError("Define 1 to 64 rules.")
    rules=[]
    total=0
    for field in fields:
        if not isinstance(field,dict) or field.get("type") not in [k.upper() for k in FIELDS]:
            raise ValueError("Choose Animal, Hemisphere, Region or Condition.")
        name=field["type"].title()
        keys={"type","mode"}
        if name=="Condition":
            if not isinstance(field.get("axisLabel",""),str):
                raise ValueError("Use text for the axis label.")
            keys.add("axisLabel")
            name=text(field.get("axisLabel") or "Condition").strip()
        mode=field.get("mode")
        if mode=="capture":
            keys.add("pattern")
            patterns=[(None,compile_pattern(field.get("pattern")))]
        elif mode=="alias":
            keys.add("values")
            values=field.get("values")
            if not isinstance(values,list) or not 1<=len(values)<=64:
                raise ValueError("Enter 1 to 64 alias values.")
            patterns=[]
            for entry in values:
                if not isinstance(entry,dict) or set(entry)!={"canonical","match"}:
                    raise ValueError("Each alias needs a canonical label and matching patterns.")
                label=text(entry["canonical"])
                matches=entry["match"]
                if not isinstance(matches,list) or not 1<=len(matches)<=32:
                    raise ValueError("Each value needs 1 to 32 matching patterns.")
                patterns.extend((label,compile_pattern(p)) for p in matches)
        else:
            raise ValueError("Choose capture or alias.")
        total+=len(patterns)
        if total>256 or set(field)-keys:
            raise ValueError("Check rule fields and the limit of 256 patterns.")
        rules.append((name,patterns))
    return rules


def resolve(rules,seed):
    if len(seed)>4096:
        raise ValueError("Image names cannot exceed 4096 characters.")
    result={}
    for field,patterns in rules:
        spans=[]
        value=None
        for label,pattern in patterns:
            for i,m in enumerate(pattern.finditer(seed,timeout=.05)):
                if i>=256 or len(spans)>=512:
                    raise ValueError(f"Too many matches for {field}.")
                if label is None:
                    found=m[1] if pattern.groups and m[1] is not None else m[0]
                    if not found.strip():
                        continue
                    if value is not None and found!=value:
                        raise ValueError(f"Ambiguous {field}: {value} and {found}.")
                    value=found
                else:
                    for start,end,prior in spans:
                        if prior!=label and start<m.end() and m.start()<end:
                            raise ValueError(f"Ambiguous {field}: {prior} overlaps {label}.")
                    spans.append((m.start(),m.end(),label))
                    if value is None:
                        value=label
        if value is not None:
            if field in result and result[field]!=value:
                raise ValueError(f"Ambiguous {field}: {result[field]} and {value}.")
            result[field]=value
    return result
