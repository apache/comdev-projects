"""
   Some utilities for working with URLs
   Works with Python2 and Python3
"""

import json
import os
from os.path import join, getmtime, basename
import shutil
import io
import errno

# Allow for Python2/3 differences
try:
    from urllib.request import urlopen, Request
    from urllib.error import HTTPError, URLError
    from urllib.parse import urlparse
    from http.client import HTTPException
    _PY3 = True
except ImportError:
    from urllib2 import urlopen, Request
    from urllib2 import HTTPError, URLError
    from urlparse import urlparse
    from httplib import HTTPException
    from io import open # needed for encoding
    _PY3 = False

import time
import calendar

# time format used in Last-Modified/If-Modified-Since HTTP headers
_HTTP_TIME_FORMAT = '%a, %d %b %Y %H:%M:%S GMT'

URL_TIMEOUT = 60.0 # timeout for URL requests (may need tweaking)
USER_AGENT = 'projects.apache.org' # sent with every request

# Retry settings for downloads. The jobs run unattended overnight, so a long
# total wait (10+20+40+80+160 = 310 seconds) is fine and much better than
# giving up and publishing stale data.
RETRY_STATUS = frozenset([429, 500, 502, 503, 504]) # HTTP codes worth retrying
RETRIES = 5 # retries after the first attempt
BACKOFF = 10.0 # seconds before the first retry; doubles each time
MAX_WAIT = 300.0 # never wait longer than this, even if Retry-After says so

# Errors that mean "the network or server had a problem" (as opposed to a bug).
# HTTPError, URLError, timeouts and connection errors are all OSError.
NETWORK_ERRORS = (OSError, HTTPException)

def is_transient(err):
    """
    Is this error worth retrying?
    True for timeouts, dropped connections and HTTP 429/5xx.
    False for other HTTP errors (404, 304, ...) and for anything that is not a network error.
    """
    if isinstance(err, HTTPError):
        return err.code in RETRY_STATUS
    return isinstance(err, NETWORK_ERRORS)

def _retry_after(err):
    """Seconds requested by a Retry-After header (numeric form only), or None"""
    try:
        value = err.headers.get('Retry-After')
        return float(value) if value is not None else None
    except (AttributeError, TypeError, ValueError):
        return None

def with_retries(fn, retries=None, delay=None, transient=is_transient, label=''):
    """
        Call fn() and return its result, retrying if it raises a transient error.

        Waits delay, 2*delay, 4*delay ... seconds between attempts (or the
        server's Retry-After, if it sent one). The last error is re-raised
        when the attempts are used up. Errors that are not transient are
        raised immediately.

        @param fn: function taking no arguments (it should do the whole
            download, including reading the body, so a dropped connection is retried)
        @param retries: number of retries after the first attempt (default RETRIES)
        @param delay: seconds before the first retry (default BACKOFF)
        @param transient: function(exception) -> bool (default is_transient)
        @param label: text for the log message, usually the URL
    """
    if retries is None:
        retries = RETRIES
    if delay is None:
        delay = BACKOFF
    attempt = 0
    while True:
        try:
            return fn()
        except Exception as err: # pylint: disable=broad-except
            # (re-raised below unless it is a transient error)
            if attempt >= retries or not transient(err):
                raise
            wait = _retry_after(err)
            if wait is None:
                wait = delay * (2 ** attempt)
            wait = min(wait, MAX_WAIT)
            attempt += 1
            print("WARN: %s %s: %s; retry %d of %d in %g seconds" %
                  (label or 'request', type(err).__name__, err, attempt, retries, wait))
            time.sleep(wait)

# Allow callers to check HTTP code from Python2 and 3
def isHTTPNotFound(e):
    return type(e) == HTTPError and e.code == 404

def touchFile(f, t):
    if _PY3:
        os.utime(f, times=(t, t))
    else:
        os.utime(f, (t, t))

def mod_date(t):
    """
        get file mod date in suitable format for If-Modified-Since
        e.g. Thu, 15 Nov 2012 16:38:51 GMT
        @param t: the time in seconds
        @return:  None if t < 0
    """
    if t < 0:
        return None
    return time.strftime(_HTTP_TIME_FORMAT, time.gmtime(t))

def getIfNewer(url, sinceTime=None, encoding=None, errors=None, silent=False, debug=False, method='GET'):
    """
        Get a URL if it is newer
    
        @param url: the url to fetch (required)
        @param sinceTime: the most recent Last-Modified string (format as per mod_date())
        @param encoding: the encoding to use (default 'None')
        @param errors: If encoding is provided, this specifies the on-error action (e.g. 'ignore')
        @param silent: whether to print the url and headers (default True)
        @param debug: whether to print additional info (default False)
        @param method: the HTTP method to use (default GET)

        @return: (lastMod, response)
        - lastMod: the Last-Modified string (from sinceTime if the URL is not later) may be None
        - response: the HTTPResponse (encoding == None) or TextIOBase object.
         'None' if the URL is not newer
        @raise urllib.error.HTTPError: if URL not found or other error
    """
    headers = {"User-Agent": USER_AGENT}
    if sinceTime:
        headers["If-Modified-Since"] = sinceTime
    response = None
    try:
        if not silent: print("%s %s" % (url, headers))
        req = Request(url, headers=headers, method=method)
        resp = with_retries(lambda: urlopen(req, timeout=URL_TIMEOUT), label=url)
        # Debug - detect why json sometimes returned as HTML but no error code
        if debug and not silent: print("STATUS %s" % resp.getcode()) # Works for Py2/3
        if debug and not silent: print(resp.headers)
        try:
            lastMod = resp.headers['Last-Modified']
            if not lastMod: # e.g. responses to git blob-plain URLs don't seem to have dates
                lastMod = None
        except KeyError: # python2 raises this for missing headers
            lastMod = None
        if encoding:
            response = io.TextIOWrapper(resp, encoding=encoding, errors=errors)
        else:
            response = resp
    except HTTPError as err:
        if err.code == 429: # Too many requests
            # There may be some useful info in the headers
            print(f"{url} {err.code} {err.hdrs._headers}")
        if err.code == 304:
            lastMod = sinceTime # preserve timestamp
        else:
            raise
    return lastMod, response

def URLopen(url, sinceTime=None, encoding=None, errors=None, silent=True, debug=False, method='GET'):
    """
    Get the URL response as for getIfNewer, but default to silent=True and omit lastMod from reply
    """
    _, response = getIfNewer(url, sinceTime=sinceTime, encoding=encoding, errors=errors, silent=silent, debug=debug, method=method)
    return response

def fetch(url, parse=None, timeout=URL_TIMEOUT):
    """
        Download a URL completely, retrying transient failures (see with_retries).
        The body is read inside the retry, so a dropped connection is retried too.

        @param url: the url to fetch (required)
        @param parse: optional function(bytes) -> value. If it raises ValueError
            (truncated or garbled content) the download is retried as well.
        @param timeout: seconds (default URL_TIMEOUT)
        @return: the body as bytes, or parse(body) if parse was given
        @raise: HTTPError, URLError etc. if the retries are used up, ValueError if parse keeps failing
    """
    def download():
        resp = urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout)
        try:
            data = resp.read()
        finally:
            resp.close()
        return parse(data) if parse else data
    return with_retries(download, label=url,
                        transient=lambda e: is_transient(e) or (parse is not None and isinstance(e, ValueError)))

def fetch_json(url, check=None, timeout=URL_TIMEOUT):
    """
        Download a URL and parse it as UTF-8 JSON, retrying transient failures.

        @param check: optional function(value); raise ValueError to reject the content
            (e.g. a truncated file). A rejected download is retried.
    """
    def parse(data):
        value = json.loads(data.decode('utf-8'))
        if check:
            check(value)
        return value
    return fetch(url, parse=parse, timeout=timeout)

def URLexists(url):
    """
    Does the URL exist?
    Uses HEAD to check
    """
    try:
        getIfNewer(url, method='HEAD', silent=True)
        return True
    except (NETWORK_ERRORS + (ValueError,)): # ValueError: malformed URL
        return False

def findRelPath(relpath):
    for d in ['./','../','../../']: # we may located at same level or 1 or 2 below
        folder = join(d,relpath)
        if os.path.isdir(folder):
            return folder
    raise OSError("Cannot find path " + relpath)

class UrlCache(object):
    """
        Creates a cache for URLs.
        The file modification time is set to the Last-Modified header of the URL (if any)
        If a check interval is specified (>0),
        a hidden marker file is used to record the last check time (unless useFileModTime==True)

        @param cachedir: the cache directory to use 
            (default data/cache; this is assumed to be at the current directory, its parent or grandparent)
        @param interval: minimum interval between checks for updates to the URL (default 300 secs)
            if set to -1, never checks (intended for testing only)  
            if set to 0, always checks (primarily intended for testing, also useful where URLs support If-Modified-Since)
        @return: the instance to use with the get() method
    """
    # get file mod_date
    def __file_mtime(self, filename):
        try:
            t = getmtime(filename)
        except OSError as e:
            if not e.errno == errno.ENOENT:
                raise e
            t = -1 # so cannot be confused with a valid mtime
        return t

    def __init__(self, cachedir=None, interval=300, silent=False, debug=False):
        __CACHE = 'data/cache'
        self.__interval = interval
        self.__cachedir = None
        self.__silent = silent
        self.__debug = debug and not silent # don't allow debug if silent
        if cachedir: # assumed to be correct
            self.__cachedir = cachedir
        else:
            self.__cachedir = __CACHE # will be overwritten if actually found
            self.__cachedir = findRelPath(__CACHE)
        
        if os.path.isdir(self.__cachedir):
            if not self.__silent: print("Cachedir: %s" % self.__cachedir)
        else:
            raise OSError("Could not find cache directory '%s'" % self.__cachedir)

    def __getname(self, name):
        return join(self.__cachedir, name)

    def __getMarker(self, name):
        return join(self.__cachedir, '.' + name)

    def _deleteCacheFile(self, name):# intended mainly for debug use
        path = self.__getname(name)
        try:
            os.remove(path)
        except OSError as e:
            if not e.errno == errno.ENOENT:
                raise e
        dotpath = self.__getMarker(name)
        try:
            os.remove(dotpath)
        except OSError as e:
            if not e.errno == errno.ENOENT:
                raise e

    def get(self, url, name, encoding=None, errors=None, useFileModTime=False):
        """
            Check if the filename exists in the cache.
            If it does not, or if it does and the URL has not been checked recently,
            then try to download the URL using If-Modified-Since.
            The URL is downloaded to a temporary file and renamed to the filename
            to reduce the time when the file is being updated.
            The interval parameter is used to determine how often to check if the URL has changed.
            (this is mainly intended to avoid excess URL requests in unit testing).
            If this is set to -1, then the URL will only be downloaded once. 
            @param url: the url to fetch (required)
            @param name: the name to use in the cache (required)
            @param encoding: the encoding to use (default None)
            @param errors: If encoding is provided, this specifies the on-error action (e.g. 'ignore')
                        (default None)
            @param useFileModTime: whether to use the file modification time as the last check time
            If not, a hidden marker file is used (default false). Set this to true for URLs that don't
            provide a Last-Modified header
            @return: the opened stream, using the encoding if specified. Otherwise opened in binary mode. 
        """
        if name == None:
            name = basename(urlparse(url).path)
            if name == '': # no-name URL
                import re
                # convert URL to file name: replace all but alphanum and '-'
                name = re.sub(r'[^\w]+','_',url)
        target=self.__getname(name)
        fileTime = self.__file_mtime(target)
        if useFileModTime:
            check = self.__getname(name)
        else:
            check = self.__getMarker(name)
        upToDate = False
        if fileTime >= 0:
            if self.__interval == -1:
                if not self.__silent: print("File %s exists and URL check has been disabled" % name)
                upToDate = True
            elif self.__interval == 0:
                if not self.__silent: print("File %s exists and check interval is zero" % name)
            else:
                checkTime = self.__file_mtime(check)
                now = time.time()
                diff = now - checkTime
                if diff < self.__interval:
                    if not self.__silent: print("Recently checked: %d < %d, skip check for %s" % (diff, self.__interval, name))
                    upToDate = True
                else:
                    if checkTime >= 0:
                        if not self.__silent: print("Not recently checked: %d > %d (%s)" % (diff, self.__interval, name))
                    else:
                        if not self.__silent: print("Not recently checked (%s)" % name)
        else:
            if not self.__silent: print("Not found %s " % name)

        if not upToDate:
            sinceTime = mod_date(fileTime)
            lastMod, response = getIfNewer(url, sinceTime, silent=self.__silent, debug=self.__debug)
            if response: # we have a new version
                if lastMod:
                    try:
                        lastModT = calendar.timegm(time.strptime(lastMod, _HTTP_TIME_FORMAT))
                    except ValueError:
                        lastModT = 0
                else:
                    lastModT = 0
                
                tmpFile = target + ".tmp"
                with open(tmpFile,'wb') as f:
                    shutil.copyfileobj(response, f)
                if not useFileModTime:
                    # store the last mod time as the time of the file
                    try:
                        touchFile(tmpFile, lastModT)
                    except FileNotFoundError: # this can happen if another thread refreshes the file
                        pass
                os.rename(tmpFile, target) # seems to preserve file mod time
                if lastMod:
                    if fileTime > 0:
                        if not self.__silent: print("Downloaded new version of %s (%s > %s)" % (name, lastMod, sinceTime))
                    else:
                        if not self.__silent: print("Downloaded new version of %s (%s)" % (name, lastMod))
                else:
                    if not self.__silent: print("Downloaded new version of %s (undated)" % (name))
            else:
                if not self.__silent: print("Cached copy of %s is up to date (%s)" % (name, lastMod))

    
            if self.__interval > 0: # no point creating a marker file if we won't be using it
                if useFileModTime:
                    os.utime(check, None) # touch the marker file
                else:
                    with open(check,'a', encoding='utf-8'):
                        os.utime(check, None) # touch the marker file

        if encoding:
            return open(target, 'r', encoding=encoding, errors=errors)
        else:
            return open(target, 'rb')

def main():
    print(URLexists('https://www.apache.org/'))
    print(URLexists('https://www.apache.org/__'))
    print(URLexists('https://__.apache.org/'))
    resp = URLopen('https://www.apache.org/')
    print(resp.headers)

    try:
        fc = UrlCache(cachedir='x')
        raise AssertionError("Expected OSError")
    except OSError as ex:
        print('Expected: %s' % ex)
    fc = UrlCache(interval=0)
    name = "_wao.html"
    fc._deleteCacheFile(name) # pylint: disable=protected-access
    icla_info = fc.get("https://www.apache.org/", name, encoding='utf-8')
    print(icla_info.readline().rstrip())
    print(icla_info.readline().rstrip())
    print(icla_info.readline().rstrip())
    print(icla_info.readline().rstrip())
    icla_info = fc.get("https://www.apache.org/", name, encoding='utf-8')
    fc._deleteCacheFile(name) # pylint: disable=protected-access

if __name__ == '__main__':
    main()
