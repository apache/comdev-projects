#!/usr/bin/env python3

"""

Module to give access to data from committee-info.json

This module acts as the gatekeeper for all access to committee-info.json
which is cached from https://whimsy.apache.org/public/committee-info.json

"""

import sys
if sys.hexversion < 0x03000000:
    raise ImportError("This script requires Python 3")
from os.path import dirname, abspath, join
from inspect import getsourcefile
import time
import calendar
import json

MYHOME = dirname(abspath(getsourcefile(lambda:0))) # automatically work out home location so can run the code anywhere
# we assume that this script is located one level below the top
COMDEV_HOME=dirname(MYHOME)
CACHE_DIR=join(COMDEV_HOME,'data','cache')
URL='https://whimsy.apache.org/public/committee-info.json'
NAME='committee-info.json'
FILE=join(CACHE_DIR, NAME)

# urlutils.py is in the cronjobs directory next to this one
sys.path.insert(0, join(MYHOME, 'cronjobs'))
from urlutils import UrlCache # pylint: disable=wrong-import-position
print(FILE)
INTERVAL=300 # code won't recheck for updated HTTP file until this number of seconds has elapsed

cidata = {} # The data read from the file

def update_cache():
    """Download committee-info.json if the cached copy is out of date, then load it"""
    global cidata # Python defaults to creating a local variable
    # UrlCache sends If-Modified-Since, retries transient failures and checks
    # for updates at most once every INTERVAL seconds
    with UrlCache(cachedir=CACHE_DIR, interval=INTERVAL).get(URL, NAME, encoding='utf-8') as f:
        cidata = json.load(f)

update_cache() # done when loading

def chairs():

    cttees = cidata['committees']

    chairjson={}
    for ctte in cttees:
        c = cttees[ctte]
        if not c['pmc']:
            continue
        chs = c['chair']
        ch = None
        for ch in chs: # allow for multiple chairs
            break
        name = 'Apache %s' % c['display_name']
        if ch:
            chairjson[name] = chs[ch]['name']

    return chairjson

def cycles():

    cttees = cidata['committees']

    reportcycles={}
    for ctte in cttees:
        c = cttees[ctte]
        if not c['pmc']:
            continue
        reportcycles[ctte] = c['report']
    return reportcycles

"""
Returns an array of entries of the form:

    "abdera": {
      "fullname": "Apache Abdera",
      "mail_list": "abdera",
      "established": "2008-11",
      "report": [
        "February",
        "May",
        "August",
        "November"
      ],
       "reporting": 2,
      "chair": {
        "nick": "antelder",
        "name": "Ant Elder"
        },
      "pmc": true
      },

"""
def committees():

    cttees = {}
    cttes = cidata['committees']
    for ent in cttes:
        ctte = cttes[ent]
        c = {}
        for key in ctte:
            # some keys need special processing
            if key == 'display_name':
                basename = ctte['display_name']
                c['fullname'] = "Apache %s" % ('mod_perl' if basename == 'Perl' else basename)
            elif key == 'chair':
                c['chair'] = None
                for ch in ctte['chair']:
                    c['chair'] = {
                    'nick': ch,
                    'name': ctte['chair'][ch]['name']}
            elif key == 'established':
                value = ctte[key]
                if value:
                    value = "%s-%s" % (value[3:7], value[0:2]) # extract year and month
                c[key] = value
            elif key == 'report':
                c[key] = ctte[key] # save original values
                value = ctte[key]
                if 'January' in value:
                    c['reporting'] = 1
                elif 'February' in value:
                    c['reporting'] = 2
                elif 'March' in value:
                    c['reporting'] = 3
                elif 'Every month' in value:
                    c['reporting'] = 0
            else:
                c[key] = ctte[key]
        cttees[ent]=c
    return cttees

def pmcdates():
    dates = {}
    
    cttes = cidata['committees']
    for ent in cttes:
        ctte = cttes[ent]
        if not ctte['pmc']:
            continue
        roster = ctte['roster']
        est = ctte['established']
        date = 0
        if not est == None:
            # convert mm/yyyy to date (drop any subsequent text)
            try:
                date = calendar.timegm(time.strptime(est[0:7], '%m/%Y'))
            except Exception as e:
                print("Date parse error for %s: %s %s" % (ent, est, e))
        dates[ent] = {'pmc': [est, date], 'roster': {} }
        ids = {}
        for idk in roster:
            rid = roster[idk]
            try:
                date = calendar.timegm(time.strptime(rid['date'], '%Y-%m-%d'))
            except Exception:
                print("Date parse error for %s: %s %s" % (ent, rid['date'], e))
                date = 0
            ids[idk] = [rid['name'], date]
        dates[ent]['roster'] = ids
    return dates

"""
Return dict of ids and names
"""
def pmcnames():
    names = {}
    
    cttes = cidata['committees']
    for ent in cttes:
        ctte = cttes[ent]
        if not ctte['pmc']:
            continue
        names[ent] = ctte['display_name']

    return names
