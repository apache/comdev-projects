#!/usr/bin/python3

"""

Reads:
https://svn.apache.org/repos/asf/
https://gitbox.apache.org/repositories.json

Updates:
../../site/json/foundation/repositories.json

"""

import sys
from jsonutils import write_json
from urlutils import NETWORK_ERRORS, fetch, fetch_json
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


def main():
    failed = False

    # Parse svn repos
    try:
        svnPage = fetch("https://svn.apache.org/repos/asf/", timeout=120)

        parser = SVNRepoParser()
        parser.feed(svnPage.decode("utf-8"))
    except NETWORK_ERRORS + (UnicodeDecodeError,) as e:
        print("ERROR: Unable to retrieve svn repos: %s" % e, file=sys.stderr)
        failed = True


    # Parse git repos
    try:
        gitData = fetch_json("https://gitbox.apache.org/repositories.json", timeout=120)

        for committee in gitData['projects']:
            for repo in gitData['projects'][committee]['repositories']:
                repos[repo] = 'https://gitbox.apache.org/repos/asf/' + repo + '.git'
    except NETWORK_ERRORS + (ValueError, KeyError) as e:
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
