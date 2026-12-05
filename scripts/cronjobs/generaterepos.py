#!/usr/bin/python3

"""

Reads:
https://svn.apache.org/repos/asf/
https://gitbox.apache.org/repositories.json

Updates:
../../site/json/foundation/repositories.json

"""

import json
import sys
import requests
from jsonutils import write_json
from urlutils import RETRY_STATUS, with_retries
from html.parser import HTMLParser

repos = {}

class SVNRepoParser(HTMLParser):
    handleProjectData = False

    def handle_starttag(self, tag, attrs):
        if tag == 'li':
            self.handleProjectData = True

    def handle_endtag(self, tag):
        self.handleProjectData = False

    def handle_data(self, data):
        if self.handleProjectData:
            committee = data.rstrip('/')
            repos[committee + '-svn'] = 'https://svn.apache.org/repos/asf/' + committee + '/'


def _transient(err):
    """requests errors worth retrying: timeouts, connection errors, HTTP 429/5xx"""
    if isinstance(err, requests.exceptions.HTTPError):
        return err.response is not None and err.response.status_code in RETRY_STATUS
    return isinstance(err, (requests.exceptions.ConnectionError, requests.exceptions.Timeout))


def fetch(url):
    """GET url, retrying transient failures. Raises requests.exceptions.RequestException."""
    def get():
        response = requests.get(url, timeout=120)
        response.raise_for_status()
        return response
    return with_retries(get, transient=_transient, label=url)


def main():
    failed = False

    # Parse svn repos
    try:
        svnResponse = fetch("https://svn.apache.org/repos/asf/")

        parser = SVNRepoParser()
        parser.feed(svnResponse.content.decode("utf-8"))
    except requests.exceptions.RequestException as e:
        print("ERROR: Unable to retrieve svn repos: %s" % e, file=sys.stderr)
        failed = True


    # Parse git repos
    try:
        gitResponse = fetch("https://gitbox.apache.org/repositories.json")
        gitData = json.loads(gitResponse.content.decode("utf-8"))

        for committee in gitData['projects']:
            for repo in gitData['projects'][committee]['repositories']:
                repos[repo] = 'https://gitbox.apache.org/repos/asf/' + repo + '.git'
    except requests.exceptions.RequestException as e:
        print("ERROR: Unable to retrieve git repos: %s" % e, file=sys.stderr)
        failed = True

    if failed:
        # Keep the previous repositories.json rather than publish a partial list
        sys.exit("repositories.json not updated: one or more downloads failed")

    print("Writing json/foundation/repositories.json...")
    write_json(repos, "../../site/json/foundation/repositories.json", sort_keys=True, indent=0)

    print("All done!")

if __name__ == '__main__':
    main()
