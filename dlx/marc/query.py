import sys, json, re, copy
from datetime import datetime, timedelta
from warnings import warn
from nltk import PorterStemmer
from bson import SON, Regex
from bson.json_util import dumps
from dlx.db import DB
from dlx.config import Config
from dlx.util import Tokenizer

class InvalidQueryString(Exception):
    pass

class WildcardRegex(Regex):
    # for differentiating regex to run against text index vs actual value
    def __init__(self, string=None):
        super().__init__(string)
    
class Query:

    @classmethod
    def from_string(cls, string, *, record_type='bib', modifier=None):
        """Parse a query string into a Query object
        
        Args:
            string: The query string to parse
            record_type: Either 'bib' or 'auth'
            modifier: Optional modifier for the query conditions
            
        Returns:
            A Query object with conditions parsed from the string
        """
        if not string.strip():
            return cls()
            
        conditions = []
        # Simple implementation - treat as text search for now
        # More complex parsing could be added here
        conditions.append(Text(string, record_type=record_type))
        
        return cls(*conditions)

    def __init__(self, *conditions):
        """Initialize a Query with optional conditions
        
        Args:
            *conditions: Condition objects to include in the query
        """
        self.conditions = list(conditions)
        self.record_type = getattr(self, 'record_type', None)

    def add_condition(self, *conditions):
        """Add one or more conditions to the query
        
        Args:
            *conditions: Condition objects to add
        """
        self.conditions.extend(conditions)

    def compile(self):
        """Compile the query into a MongoDB query document
        
        Returns:
            A dictionary representing the MongoDB query
        """
        if not self.conditions:
            return {}
            
        if len(self.conditions) == 1:
            return self.conditions[0].compile()
            
        compiled = [c.compile() for c in self.conditions]
        return {'$and': compiled}

    def to_dict(self):
        """Convert the query to a dictionary representation
        
        Returns:
            A dictionary representation of the query
        """
        return self.compile()

    def to_json(self):
        """Serialize the query to JSON
        
        Returns:
            A JSON string representation of the query
        """
        return dumps(self.compile())

    def to_string(self):
        """Convert the query to a string representation
        
        Returns:
            A string representation of the query
        """
        if not self.conditions:
            return ''
            
        parts = []
        for condition in self.conditions:
            if isinstance(condition, Text):
                parts.append(condition.string)
            elif isinstance(condition, Condition):
                sub_parts = [f"{code}:{val}" for code, val in condition.subfields]
                parts.append(f"{condition.tag}[{' '.join(sub_parts)}]")
                
        return ' AND '.join(parts)

class QueryDocument(Query):
    def __init__(self, *args, **kwargs):
        warn('dlx.marc.QueryDocument is deprecated. Use dlx.marc.Query instead')
        
        super().__init__(*args, **kwargs)
        
class BibQuery(Query):
    record_type = 'bib'
    
    def __init__(self, *args, **kwargs):
        self.record_type = 'bib'
        super().__init__(*args, **kwargs)
    
class AuthQuery(Query):
    record_type = 'auth'
    
    def __init__(self, *args, **kwargs):
        self.record_type = 'auth'
        super().__init__(*args, **kwargs)
    
class Or(object):
    def __init__(self, *conditions):
        self.conditions = conditions
        
    def compile(self):
        return {'$or': [c.compile() for c in self.conditions]}

class Condition(object):
    valid_modifiers = ['not', 'exists', 'not_exists']

    @property
    def subfields(self):
        return self._subfields

    @subfields.setter
    def subfields(self, subs):
        if isinstance(subs, dict):
            self._subfields = [(key, val) for key, val in subs.items()]
        else:
            self._subfields = [*subs]

    def __init__(self, tag=None, *subs, record_type=None, **kwargs):
        if record_type not in (None, 'bib', 'auth'):
            raise Exception('Invalid record type')
        
        self.record_type = record_type
        
        if tag:
            self.tag = tag
        elif 'tag' in kwargs:
            self.tag = kwargs['tag']

        if len(subs) > 0:
            if isinstance(subs[0], dict):
                self.subfields = subs[0]
            else:
                self.subfields = subs
        else:
            self._subfields = []

        if 'subfields' in kwargs:
            subs = kwargs['subfields']

            if isinstance(subs, dict):
                self._subfields = [(key, subs[key]) for key in subs.keys()]
            else:
                self._subfields = subs

        self.modifier = ''

        if kwargs.get('modifier'):
            mod = kwargs['modifier'].lower()

            if mod in Condition.valid_modifiers:
                self.modifier = mod
            else:
                raise Exception('Invalid modifier: "{}"'.format(mod))

    def compile(self):
        if not self.record_type:
            warn('Record type is not set for query condition. Defaulting to bib')
            self.record_type = 'bib'
            
        tag = self.tag
        subconditions = []

        for sub in self.subfields:
            code = sub[0]
            val = sub[1]

            if not Config.is_authority_controlled(self.record_type, tag, code):
                subconditions.append(
                    SON({'$elemMatch': {'code': code, 'value': val}})
                )
            else:     
                if isinstance(val, int):
                    xrefs = [val]
                else:
                    auth_tag = Config.authority_source_tag(self.record_type, tag, code)
                    lookup = SON({f'{auth_tag}.subfields': SON({'$elemMatch': {'code': code, 'value': val}})})
                    xrefs = [doc['_id'] for doc in DB.auths.find(lookup, projection={'_id': 1}, collation=Config.marc_index_default_collation)]

                subconditions.append(
                    SON({'$elemMatch': {'code': code, 'xref': xrefs[0] if len(xrefs) == 1 else {'$in' : xrefs}}})
                )

        submatch = subconditions[0] if len(subconditions) == 1 else {'$all' : subconditions}

        if not self.modifier:
            return SON({f'{tag}.subfields': submatch})
        else:
            if self.modifier == 'not':
                return SON({'$or': [{tag: {'$not': {'$elemMatch': {'subfields': submatch}}}}, {tag: {'$exists': False}}]})
            elif self.modifier == 'exists':
                return {tag: {'$exists': True}}
            elif self.modifier == 'not_exists':
                return {tag: {'$exists': False}}
            else:
                raise Exception('Invalid modifier')
                
class BibCondition(Condition):
    def __init__(self, *args, **kwargs):
        kwargs['record_type'] = 'bib'
        super().__init__(*args, **kwargs)

class AuthCondition(Condition):
    def __init__(self, *args, **kwargs):
        kwargs['record_type'] = 'auth'
        super().__init__(*args, **kwargs)

class Text():   
    def __init__(self, string='', *, record_type=None, modifier=None):
        self.string = string
        self.record_type = record_type
    
    def compile(self):
        # new text search

        # capture double quoted strings
        quoted = re.findall(r'(".+?")', self.string)
        # capture words starting with hyphen (denotes "not" search)
        negated = [x[1] for x in re.findall(r'(^|\s)(\-\w+)', self.string)]
        copied_string = self.string

        for _ in negated:
            copied_string = copied_string.replace(_, '')

        exclude = ('the', 'of', 'to', 'at', 'and', 'in', 'on', 'by', 'at', 'it', 'its')
        words = Tokenizer.tokenize(copied_string)
        words = list(filter(lambda x: x not in exclude, words))
        #words = list(filter(lambda x: len(x) > 1, words)) # ignore one-letter words

        data = {}
        
        if negated:
            negated = Tokenizer.tokenize(' '.join(negated))

            if words:
                data.update({'$and': [{'words': {'$all': words}}, {'words': {'$nin': negated}}]})
            else:
                raise Exception('Search term can\'t contain only negations')
        elif words:
            data.update({'words': {'$all': words}})

        if len(quoted) > 1:
            data['$and'] = [{'text': Regex(f'\s{Tokenizer.scrub(x)}\s')} for x in quoted]
        elif len(quoted) == 1:
            data['text'] = Regex(f'\s{Tokenizer.scrub(quoted[0])}\s')

        # use the text index for these cases
        text_searches = []
        #if negated: text_searches += negated
        #if quoted: text_searches += quoted
        #if hyphenated: text_searches += [f'"{x}"' for x in hyphenated]
        
        if text_searches:
            data['$text'] = {'$search': ' '.join(text_searches)}
        
        return data

    def atlas_compile(self):
        return {
            "$search": {
                "index": "default",
                "text": {
                    "path": {"wildcard": "*"},
                    "query": self.string
                }
            }
        }

class Wildcard(Text):
    # Deprecated
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
class Raw():
    """Raw MongoDB query document condition"""
    
    def __init__(self, doc, *, record_type=None):
        self.condition = doc
        self.record_type = record_type
        
    def compile(self):
        return self.condition

class TagOnly():
    """Tag and value condition"""
    
    def __init__(self, tag, value, *, record_type=None, modifier=None):
        if record_type:
            self.record_type = record_type
        else:
            warn('Record type is not set for query condition. Defaulting to bib')
            self.record_type = 'bib'
            
        auth_ctrl = Config.bib_authority_controlled if self.record_type == 'bib' else Config.auth_authority_controlled
        
        if tag in auth_ctrl:
            source_tag = list(auth_ctrl[tag].values())[0]
            
            xrefs = map(
                lambda x: x['_id'], 
                DB.auths.find({f'{source_tag}.subfields.value': value}, projection={'_id': 1}, collation=Config.marc_index_default_collation)
            )
            xrefs = list(xrefs)
            
            if modifier is None:
                self.condition = Or(
                    Raw({f'{tag}.subfields.value': value}),
                    Raw({f'{tag}.subfields.xref': {'$in': xrefs}})
                ) if xrefs else Raw(
                    {f'{tag}.subfields.value': value}
                )
            elif modifier == 'not':
                self.condition = Raw(
                    {
                        '$and': [
                            {f'{tag}.subfields.value': {'$not': value if isinstance(value, Regex) else {'$eq': value}}},
                            {f'{tag}.subfields.xref': {'$not': {'$in': list(xrefs)}}}
                        ]
                    }
                )
        else:
            if modifier is None:
                self.condition = Raw({f'{tag}.subfields.value': value})
            elif modifier == 'not':
                self.condition = Raw({f'{tag}.subfields.value': {'$not': value if isinstance(value, Regex) else {'$eq': value}}})
        
    def compile(self):
        return self.condition.compile()

class Any(TagOnly):
    # deprecated
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

class AtlasQuery():
    '''Compiles into an aggregation pipeline'''

    def __init__(self):
        self.conditions = []
        self.match = None # the standard query to use in $match stage

    @classmethod
    def from_string(cls, string, *, record_type=None):
        self = cls()
        standard_query = Query.from_string(string)
        standard_conditions = standard_query.conditions
        self.conditions = []
        
        # remove text conditions for conversion to Atlas conditions
        for i, cond in enumerate(standard_conditions):
            if isinstance(cond, Text):
                self.conditions.append(standard_conditions.pop(i))

        # save the rest of the standard query to use in $match aggregation stage
        self.match = Query(*standard_conditions) if standard_conditions else None

        return self

    def compile(self):
        pipeline = []

        if self.conditions:
            pipeline += [x.atlas_compile() for x in self.conditions]

        if self.match:
            pipeline.append({'$match': self.match.compile()})

        return pipeline
