/*

   Licensed to the Apache Software Foundation (ASF) under one
   or more contributor license agreements.  See the NOTICE file
   distributed with this work for additional information
   regarding copyright ownership.  The ASF licenses this file
   to you under the Apache License, Version 2.0 (the
   "License"); you may not use this file except in compliance
   with the License.  You may obtain a copy of the License at

       https://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing,
   software distributed under the License is distributed on an
   "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
   KIND, either express or implied.  See the License for the
   specific language governing permissions and limitations
   under the License.

*/

// ----- Global hashes used throughout the script ------ \\

// Helper: normalize multi-value fields that may be arrays or comma-separated strings.
// Handles both new-style JSON arrays and legacy comma-joined strings.
function toArray(val) {
    return Array.isArray(val) ? val : (val || '').split(/,\s*/);
}
var people = {}; // committer -> name lookups
var unixgroups = {}; // unix (ldap) groups (project -> committers lookup)
var committees = {}; // id -> committee info (chair, established, group, homepage, id, name, reporting, shortdesc) (current committees)
var committeesByName = {}; // name -> committee info
var retiredCommittees = {}; // retired committees information: id -> committee info (established, retired, homepage, id, name)
var projects = {}; // Projects (excluding retired ones)
var retiredProjects = {}; // retired components: not listed, never offered for editing
var showRetired = false; // projects.html '&retired' toggle: also list retired projects
var podlings = {}; // current podlings
var podlingsHistory = {}; // Podlings history (now graduated or retired)
var repositories = {}; // source repositories id -> url

// --------- Global helpers ----------- \\

function includeJs(jsFilePath) {
    var js = document.createElement("script");

    js.type = "text/javascript";
    js.src = jsFilePath;

    document.head.appendChild(js);
}

includeJs("js/underscore-min.js");

function GetAsyncJSON(theUrl, xstate, callback) {
    var xmlHttp = null;
    if (window.XMLHttpRequest) {
        xmlHttp = new XMLHttpRequest();
    } else {
        xmlHttp = new ActiveXObject("Microsoft.XMLHTTP");
    }
    xmlHttp.open("GET", theUrl, true);
    xmlHttp.send(null);
    xmlHttp.onreadystatechange = function(state) {
        if (xmlHttp.readyState == 4 && xmlHttp.status == 200 || xmlHttp.status == 404) {
            if (callback) {
                if (xmlHttp.status == 404) {
                    callback({}, xstate);
                } else {
                    callback(JSON.parse(xmlHttp.responseText), xstate);
                }
            }
        }
    }
}

var urlErrors = []
var fetchCount = 0;
// Fetch an array of URLs, each with their description and own callback plus a final callback
// Used to fetch everything before rendering a page that relies on multiple JSON sources.
function GetAsyncJSONArray(urls, finalCallback) {
    var obj = document.getElementById('progress');
    if (fetchCount == 0 ) {
        fetchCount = urls.length;
    }

    if (urls.length > 0) {
        var a = urls.shift();
        var URL = a[0];
        var desc = a[1];
        var cb = a[2];
        var xmlHttp = null;
        if (window.XMLHttpRequest) {
            xmlHttp = new XMLHttpRequest();
        } else {
            xmlHttp = new ActiveXObject("Microsoft.XMLHTTP");
        }

        if (obj) { obj.innerHTML = "loading file #" + ( fetchCount - urls.length ) + " / " + fetchCount + "<br>" + desc }

        // The json files are regenerated nightly; don't let the browser
        // serve a stale copy (e.g. one without the new "status" field)
        var bust = (URL.indexOf('?') >= 0 ? '&' : '?') + 'd=' + new Date().toISOString().slice(0, 10);
        xmlHttp.open("GET", URL + bust, true);
        xmlHttp.onreadystatechange = function(state) {
            if (xmlHttp.readyState == 4) {
                if (cb) {
                    if (xmlHttp.status == 200) {
                        cb(JSON.parse(xmlHttp.responseText));
                    } else {
                        urlErrors.push(URL)
                        cb({});
                    }
                }
                GetAsyncJSONArray(urls, finalCallback);
            }
        }
        xmlHttp.send(null);
    }
    else {
        if (obj) { obj.innerHTML = "building page content..." }
        finalCallback();
    }
}

// See project_editor.js (not currently used)

// ------------ Project information page ------------\\

function linkCommitterIndex(cid) {
    var fullname = people[cid];
    var cl = isMember(cid) ? "member" : "committer";
    return "<a class='" + cl + "' title='" + cid + "' href='https://home.apache.org/phonebook.html?uid=" + cid + "' target='_blank'>" + fullname + "</a>";
}

function appendElementWithInnerHTML(obj,type,html) {
    var child = document.createElement(type);
    child.innerHTML = html;
    obj.appendChild(child);
    return child;
}

function appendLiInnerHTML(ul,html) {
    return appendElementWithInnerHTML(ul,'li',html);
}

function projectIdToUnixGroup(projectId, pmcName) {
    // Rerig the unix name and committee id
    var unixgroup = projectId.split("-")[0];
    /*
      Temp hack for podling names. TODO need to sort out generated names
    */
    if (projectId.indexOf("incubator-") === 0) {
      unixgroup = projectId.split("-")[1]
    }
    // special cases
    if (unixgroup === "empire") unixgroup = "empire-db";
    if (unixgroup === "community") unixgroup = "comdev";
    if (pmcName === "attic") {
      unixgroup = "attic";
    }
    return unixgroup;
}

function renderProjectPage(project, projectId) {
    var obj = document.getElementById('contents');

    var isRetired = !!retiredProjects[projectId] || (project && project.status === 'retired');
    if ((!project || !project.name) && retiredProjects[projectId]) {
        project = retiredProjects[projectId];
    }
    if ((!project || !project.name) && projects[projectId]) {
        // no project file but known project: podling (loaded from podlings.json)
        project = projects[projectId];
    }
    if (!project || !project.name) {
        obj.innerHTML = "<h2>Sorry, I don't have any information available about this project</h2>";
        return;
    }

    fixProjectName(project);
    var isIncubating = project && (project.podling || (project.pmc == 'incubator'));

    var unixgroup = projectIdToUnixGroup(projectId, project && project.pmc);

    var committeeId = isIncubating ? 'incubator' : unixgroup;
    if (!committees[unixgroup]) {
        // at least one committee has a unix group that is different from committee id: webservices (group=ws), see parsecommittees.py#group_ids
        // search instead of hard-coding the currently known case
        for (p in committees) {
            if (committees[p].group == unixgroup) {
                committeeId = p;
                break;
            }
        }
    }
    var committee = committees[committeeId];
    if (!committee) {
        obj.innerHTML = "<h2>Cannot find the PMC '" + committeeId + "' for this project. Check its committee in the release catalog.</h2>";
        return;
    }

    // Start by splitting the name, thus fetching the root name of the project, and not the sub-project.
    var description = "";
    if (project) {
        if (!_.isEmpty(project.description)) {
            description = project.description;
        } else if (!_.isEmpty(project.shortdesc)) {
            description = project.shortdesc;
        } else if (isIncubating && podlings[projectId.replace(/^incubator-/, '')] &&
                   !_.isEmpty(podlings[projectId.replace(/^incubator-/, '')].description)) {
            // podling with no catalog description: use its podlings.json entry
            description = podlings[projectId.replace(/^incubator-/, '')].description;
        } else if (!isIncubating && !_.isEmpty(committee.shortdesc)) {
            // (for podlings the committee is the Incubator, whose description
            // is about the Incubator itself, not the podling)
            description = committee.shortdesc;
        } else {
            description = "No description available";
        }
    }

    // Title + description
    obj.innerHTML = logoImg(isIncubating ? [projectId.replace(/^incubator-/, ''), unixgroup] : [projectId, committeeId]) +
        "<h1>" + project.name + newBadge(isNewProject(projectId)) + " <font size='-1'>(a project managed by the <a href='committee.html?" + committeeId + "'>" + committee.name + " Committee</a>)</font></h1>";

    // project description
    appendElementWithInnerHTML(obj,'p',description.replace(/([^\r\n]+)\r?\n\r?\n/g,function(a) { return "<p>"+a+"</p>"}));

    var ul = document.createElement('ul');

    // Base data
    appendElementWithInnerHTML(obj,'h4',"Project base data:");

    if (project.description && project.shortdesc) {
        appendLiInnerHTML(ul, "<b>Short description:</b> " + project.shortdesc);
    }

    // Categories
    if (project.category) {
        var arr = toArray(project.category);
        var pls = "";
        for (i in arr) {
            var cat = arr[i];
             // categories are downcased so fix up the anchor
            pls += "<a href='projects.html?category#" + cat.toLowerCase() + "'>" + cat + "</a> &nbsp; ";
        }
        appendLiInnerHTML(ul, "<b>Category:</b> " + pls);
    }

    // Website
    if (project.homepage) {
        appendLiInnerHTML(ul, "<b>Website:</b> <a href='" + project.homepage + "' target='_blank'>" + project.homepage + "</a>");
    }
    if (isIncubating) {
        appendLiInnerHTML(ul, "<b>Project status:</b> <a href='https://incubator.apache.org/projects/" + unixgroup + ".html' target='_blank'><span class='ppodling'>Incubating</span></a>");
    } else if (committeeId != 'attic' && !isRetired) {
        appendLiInnerHTML(ul, "<b>Project status:</b> <span class='pactive'>Active</span>");
    } else {
        appendLiInnerHTML(ul, "<b>Project status:</b> <span class='pretired'>Retired</span>");
    }

    // Committers
    if (isIncubating && unixgroups[unixgroup]) {
        var commitl = [];
        var commitgroup = unixgroups[unixgroup];
        for (i in commitgroup) {
            commitl.push(linkCommitterIndex(commitgroup[i]));
        }
        appendLiInnerHTML(ul, "<b>Committers (" + commitgroup.length + "):</b> <blockquote>" + commitl.join(", &nbsp;") + "</blockquote>");
    }

    if (project.implements) {
        var stds = document.createElement('ul');
        var impl;
        for (impl in project.implements) {
            impl = project.implements[impl];
            var std = "";
            if (impl.body) {
                std += impl.body + ' ';
            }
            if (impl.id) {
                std += "<a href='" + impl.url + "'>" + impl.id + "</a>: " + impl.title;
            } else {
                std += "<a href='" + impl.url + "'>" + impl.title + "</a>";
            }
            appendLiInnerHTML(stds, std);
        }
        appendLiInnerHTML(ul, "<b>Implemented standards</b>").appendChild(stds);
    }

    // Project data now comes from the ASF release catalog; it is edited in ATR
    if (isRetired) {
        appendLiInnerHTML(ul, "<b>Project data:</b> this project is retired and its data is no longer maintained.");
    } else if (project.source === 'release-catalog') {
        appendLiInnerHTML(ul, "<b>Project data:</b> from the <a href='https://release-catalog.apache.org/project_releases.json' target='_blank'>ASF release catalog</a>" +
            " (<a href='json/projects/" + projectId + ".json'>json</a>)" + atrBtn(projectId) +
            "<br><small style='color: #666;'>Project committers can edit this in Apache Trusted Releases, or in the <code>project:</code> block of the repository's <a href='https://github.com/apache/infrastructure-asfyaml#project-metadata' target='_blank'>.asf.yaml</a>. Everyone else: suggest changes on the project's dev list.</small>");
    } else if (project.doap) {
        appendLiInnerHTML(ul, "<b>Project data file:</b> <a href='" + project.doap + "' target='_blank'>DOAP RDF Source</a> (<a href='json/projects/" + projectId + ".json'>generated json</a>)");
    } else {
        appendLiInnerHTML(ul, "<b>Project data:</b> this project is not yet in the <a href='https://releases.apache.org/' target='_blank'>Apache Trusted Releases</a> catalog.");
    }
    // Activity metrics
    appendLiInnerHTML(ul, "<b>Activity:</b> <a href='/metrics/project.html?id=" + unixgroup + "'>Community activity metrics</a>");

    // maintainer
    if (project.maintainer) {
        var mt;
        var maintainers = "";
        for (mt in project.maintainer) {
            mt = project.maintainer[mt];
            if (mt.mbox) {
                var id = mt.mbox;
                id = id.substr(id.indexOf(':') + 1);
                id = id.substr(0, id.indexOf('@'));
                if (people[id]) {
                    maintainers += linkCommitterIndex(id) + "&nbsp; ";
                } else {
                    maintainers += "<a href='" + mt.mbox + "'>" + mt.name + "</a>&nbsp; ";
                }
            } else {
                maintainers += mt.name + "&nbsp; ";
            }
        }
        appendLiInnerHTML(ul, "<b>Project data maintainer(s):</b> " + maintainers);
    }

    obj.appendChild(ul);

    // Code data
    appendElementWithInnerHTML(obj,'h4',"Development:");
    ul = document.createElement('ul');

    if (project['programming-language']) {
        var pl = project['programming-language'];
        var arr = toArray(pl);
        var pls = "";
        for (i in arr) {
            pls += "<a href='projects.html?language#" + arr[i] + "'>" + arr[i] + "</a>&nbsp; ";
        }
        appendLiInnerHTML(ul, "<b>Programming language:</b> " + pls);
    }

    if (project['bug-database']) {
        var bd = project['bug-database'];
        var arr = bd.split(/,\s*/);
        var bds = "";
        for (i in arr) {
            bds += "<a href='" + arr[i] + "'>" + arr[i] + "</a>&nbsp; ";
        }
        appendLiInnerHTML(ul, "<b>Bug-tracking:</b> " + bds);
    }

    if (project['mailing-list']) {
        var ml = project['mailing-list'];
        var xml = ml;
        // email instead of link?
        if (ml.match(/@/)) {
            xml = "mailto:" + ml;
        }
        appendLiInnerHTML(ul, "<b>Mailing list(s):</b> <a href='" + xml + "'>" + ml + "</a>");
    }

    // repositories
    if (project.repository) {
        var r;
        for (r in project.repository) {
            r = project.repository[r];
            if (r.indexOf("svn") > 0) {
                appendLiInnerHTML(ul, "<b>Subversion repository:</b> <a target=*_blank' href='" + r + "'>" + r + "</a>");
            } else if (r.indexOf("git") > 0) {
                appendLiInnerHTML(ul, "<b>Git repository:</b> <a target=*_blank' href='" + r + "'>" + r + "</a>");
            } else {
                appendLiInnerHTML(ul, "<b>Repository:</b> <a target=*_blank' href='" + r + "'>" + r + "</a>");
            }
        }
    }

    obj.appendChild(ul);

    // releases
    appendElementWithInnerHTML(obj,'h4',"Releases <font size='-2'>(from the <a href='https://release-catalog.apache.org/project_releases.json' target='_blank'>ASF release catalog</a>)</font>:");
    ul = document.createElement('ul');
    if (project['download-page']) {
        appendLiInnerHTML(ul, "<b>Download:</b> <a href='" + project['download-page'] + "' target='_blank'>" + project['download-page'] + "</a>");
    }
    if (project.release) {
        project.release.sort(function(a,b){// reverse date order (most recent first)
            var ac = a.created ? a.created : '1970-01-01';
            var bc = b.created ? b.created : '1970-01-01';
            if(ac < bc) return 1;
            if(ac > bc) return -1;
            return 0;});
        // Newest 5 shown; the rest collapsed under a <details> twisty
        var SHOWN = 5, older = null;
        for (var ri = 0; ri < project.release.length; ri++) {
            var r = project.release[ri];
            var html = "<b>" + (r.revision ? r.revision : r.version) + "</b>";
            html += " (" + (r.created ? r.created : 'unknown') + ")";
            if (ri < SHOWN) {
                appendLiInnerHTML(ul, html + ": " + r.name);
            } else {
                if (!older) {
                    var det = document.createElement('details');
                    det.innerHTML = "<summary>" + (project.release.length - SHOWN) + " older releases</summary>";
                    older = document.createElement('ul');
                    det.appendChild(older);
                    obj.appendChild(ul);
                    obj.appendChild(det);
                }
                appendLiInnerHTML(older, html + ": " + r.name);
            }
        }
        if (older) return;
    }
    obj.appendChild(ul);
}


/*
 * Old project IDs (from the DOAP era) that the rules in resolveProjectId() can't
 * work out, mapped to their release-catalog keys. One-time table from the
 * Oct 2026 switch to the release catalog; it should not need to grow.
 */
var idAliases = {
    "accumulo-fluo": "fluo",
    "accumulo-fluo_recipes": "fluo-recipes",
    "accumulo-fluo_yarn": "fluo-yarn",
    "ant-antunit": "ant-antlibs-antunit",
    "ant-compress": "ant-antlibs-compress",
    "ant-props": "ant-antlibs-props",
    "attic-oltu_-_parent": "oltu-parent",
    "attic-open_climate_workbench": "climate",
    "attic-traffic_control": "trafficcontrol",
    "commons-chain__dormant_": "commons-chain",
    "commons-functor__dormant_": "commons-functor",
    "commons-ognl__dormant_": "commons-ognl",
    "commons-proxy__dormant_": "commons-proxy",
    "lucenenet-lucenedotnet": "lucenenet",
    "ponymail-pony_mail": "ponymail",
    "xalan-for_c++_xslt_processor": "xalan-c",
    "xalan-for_java_xslt_processor": "xalan-j",
    "xerces-for_c++_xml_parser": "xerces-c",
    "xerces-for_java_xml_parser": "xerces-j",
    "xerces-for_perl_xml_parser": "xerces-p",
    "xerces-xml_commons_external": "xerces-xml-commons",
    "xmlgraphics-xml_graphics_commons": "xmlgraphics-commons"
};

/*
 * Map an old or shorthand project ID onto one that exists, so old links keep
 * working after the switch to release-catalog keys:
 *   ossie            -> incubator-ossie   (bare podling name)
 *   attic-cocoon     -> cocoon            (catalog keys drop the attic- prefix)
 *   cocoon           -> attic-cocoon      (and the reverse, for old-style data)
 *   apr-portable_runtime -> apr-portable-runtime (underscores became hyphens)
 * Returns the ID unchanged if it already exists or nothing matches.
 */
function resolveProjectId(id) {
    if (!id || projects[id] || retiredProjects[id]) return id;
    if (idAliases[id] && (projects[idAliases[id]] || retiredProjects[idAliases[id]])) return idAliases[id];
    var bases = [id, id.replace(/_/g, '-')];
    var cands = [];
    bases.forEach(function (b) {
        var bare = b.replace(/^(attic|incubator)-/, '');
        cands.push(b, bare, 'incubator-' + bare, 'attic-' + bare);
    });
    for (var i = 0; i < cands.length; i++) {
        if (projects[cands[i]] || retiredProjects[cands[i]]) return cands[i];
    }
    return id;
}

function buildProjectPage() {
    var projectId = document.location.search.substr(1);
    // Accept old or shorthand IDs (bare podling names, attic-foo, old DOAP
    // IDs) and redirect to the current one; see resolveProjectId()
    var resolvedId = resolveProjectId(projectId);
    if (resolvedId !== projectId) {
        projectId = resolvedId;
        if (window.history && window.history.replaceState) {
            window.history.replaceState(null, "", "project.html?" + projectId + document.location.hash);
        } else {
            document.location.replace("project.html?" + projectId + document.location.hash);
            return;
        }
    }
    // Use the entry already loaded from json/foundation/projects.json, so the
    // listings and the project page always come from the same file. The
    // per-project json/projects/<id>.json files are still published for
    // outside use, but are only fetched for anything not in projects.json.
    var loaded = projects[projectId] || retiredProjects[projectId];
    if (loaded && loaded.source === 'release-catalog') {
        renderProjectPage(loaded, projectId);
        return;
    }
    GetAsyncJSON("json/projects/" + projectId + ".json?" + Math.random(), projectId, renderProjectPage)
}

// extract committee name from repo name
function repoToCommittee(reponame) {
    if (reponame.startsWith('empire-db')) {
        return 'empire-db';
    }
    // Allow for SVN repo using old name
    if (reponame.startsWith('webservices')) {
        return 'ws';
    }    
    return reponame.split('-')[0];
}

// Button linking to a project's metadata editor in Apache Trusted Releases (ATR).
// TODO: only show it to people who can edit (needs a login / ATR permission check).
// ATR project keys are the release-catalog keys we use as project ids.
function atrBtn(key, label) {
    return " &nbsp; <a href='https://releases.apache.org/projects/" + encodeURIComponent(key) + "?tab=metadata' rel='nofollow' target='_blank'" +
           " style='display: inline-block; background: #c24a00; color: #fff; padding: 3px 10px; border-radius: 4px;" +
           " text-decoration: none; font-weight: bold; font-size: 90%;'>" + (label || "Edit metadata") + "</a>";
}

function renderCommitteePage(committeeId) {
    var obj = document.getElementById('contents');

    if (!committees[committeeId]) {
        obj.innerHTML = "<h2>Sorry, I don't have any information available about this committee</h2>";
        return;
    }

    var unixgroup = committeeId; // there are probably a few exceptions...
    var committee = committees[committeeId];

    obj.innerHTML = logoImg([committeeId]) + "<h1>" + committee.name + newBadge(isNewCommittee(committeeId)) + " Committee <font size='-2'>(also called PMC or <a href='https://www.apache.org/#projects-list' target='_blank'>Top Level Project</a>)</font></h1>";

    var description;
    if (!_.isEmpty(committee.shortdesc)) {
        description = committee.shortdesc;
    } else {
        description = "Missing from https://whimsy.apache.org/public/ committee-info.json";
    }

    appendElementWithInnerHTML(obj, 'h4', "Description <font size='-2'>(from <a href='https://whimsy.apache.org/public/' target='_blank'>committee-info</a>)</a>:");

    appendElementWithInnerHTML(obj,'p',description.replace(/([^\r\n]+)\r?\n\r?\n/g,function(a) { return "<p>"+a+"</p>"}));

    appendElementWithInnerHTML(obj, 'h4', "Charter <font size='-2'>(from PMC data file)</a>:");

    var charter;
    if (!_.isEmpty(committee.charter)) {
        charter = committee.charter;
    } else {
        charter = "Missing";
    }

    appendElementWithInnerHTML(obj,'p',charter.replace(/([^\r\n]+)\r?\n\r?\n/g,function(a) { return "<p>"+a+"</p>"}));

    var ul = document.createElement('ul');

    // Projects are listed above this heading (inserted below once built)
    var dataHeading = appendElementWithInnerHTML(obj, 'h4', "Committee data:");

    appendLiInnerHTML(ul, "<b>Website:</b> <a href='" + committee.homepage + "' target='_blank'>" + committee.homepage + "</a>");

    appendLiInnerHTML(ul, "<b>Committee established:</b> " + committee.established);

    // VP
    appendLiInnerHTML(ul, "<b>PMC Chair:</b> " + linkCommitterIndex(committee.chair));

    // Reporting cycle
    var cycles = ["every month", "January, April, July, October", "February, May, August, November", "March, June, September, December"];
    var minutes = committee.name.substr("Apache ".length).replace(/ /g, '_');
    // does not work for APR and Logging Services currently
    if (committeeId == 'apr') {
        minutes = 'Apr';
    } else if (committeeId == 'logging') {
        minutes = 'Logging';
    }
    appendLiInnerHTML(ul, "<b>Reporting cycle:</b> " + cycles[committee.reporting] + ", see <a href='https://whimsy.apache.org/board/minutes/" + minutes + ".html' target='_blank'>minutes</a>");

    // PMC
    if (committee.roster) { // check we have the data
        var pmcl = [];
        for (i in committee.roster) {
            pmcl.push(linkCommitterIndex(i));
        }
        if (pmcl.length > 0) {
            appendLiInnerHTML(ul, "<b>PMC Roster <font size='-1'>(from <a href='https://whimsy.apache.org/public/' target='_blank'>committee-info</a>; updated daily)</font> (" + pmcl.length + "):</b> <blockquote>" + pmcl.join(",&nbsp; ") + "</blockquote>");
        } else {
            appendLiInnerHTML(ul, "<b>PMC Roster not found in committee-info.txt (check that Section 3 has been updated)</b>");
        }
    }

    // Committers
    if (unixgroups[unixgroup]) {
        var commitl = [];
        var commitgroup = unixgroups[unixgroup];
        for (i in commitgroup) {
            commitl.push(linkCommitterIndex(commitgroup[i]));
        }
        appendLiInnerHTML(ul, "<b>Committers; updated daily (" + commitgroup.length + "):</b> <blockquote>" + commitl.join(",&nbsp; ") + "</blockquote>");
    }

    // rdf
    if (committee.rdf) {
        appendLiInnerHTML(ul, "<b>PMC data file:</b> <a href='" + committee.rdf + "' target='_blank'>RDF Source</a>");
    }
    // Activity metrics
    appendLiInnerHTML(ul, "<b>Activity:</b> <a href='/metrics/project.html?id=" + committeeId + "'>Community activity metrics</a>");


    obj.appendChild(ul);

    var subprojects = [];
    for (p in projects) {
        if (projects[p].pmc == committeeId) {
            subprojects.push(p);
        }
    }
    if (subprojects.length == 0) {
       if (committeeId != 'labs') {
            // if a committee has no catalog entry, consider there is a default one with the id of the committee
            // only Labs doesn't manage projects
            subprojects.push({ 'id': committeeId, 'name': committee.name, 'pmc': committeeId });
        }
    } else {
        var projH = document.createElement('h4');
        projH.innerHTML = "Projects managed by this Committee:";
        obj.insertBefore(projH, dataHeading);

        ul = document.createElement('ul');
        for (var p in subprojects.sort()) {
            p = subprojects[p];
            appendLiInnerHTML(ul, projectLink(p) +
                (projects[p] && projects[p].source === 'release-catalog' ? atrBtn(p) : ""));
        }
        obj.insertBefore(ul, dataHeading);
    }

    // Retired projects: collapsed, never with an Edit metadata button
    var retiredHere = [];
    for (var rp in retiredProjects) {
        if (retiredProjects[rp].pmc == committeeId) retiredHere.push(rp);
    }
    if (retiredHere.length > 0) {
        retiredHere.sort();
        var det = document.createElement('details');
        det.innerHTML = "<summary>Show retired projects (" + retiredHere.length + ")</summary>";
        var rul = document.createElement('ul');
        for (var k = 0; k < retiredHere.length; k++) {
            appendLiInnerHTML(rul, "<a href='project.html?" + retiredHere[k] + "'>" +
                retiredProjects[retiredHere[k]].name + "</a> <span class='pretired'>Retired</span>");
        }
        det.appendChild(rul);
        obj.insertBefore(det, dataHeading);
    }

    var repos = [];
    for (var r in repositories) {
        if (committeeId == repoToCommittee(r)) {
            repos.push(r);
        }
    }
    if (repos.length > 0) {
        appendElementWithInnerHTML(obj, 'h4', 
            "Source repositories managed by this Committee <font size='-2'>" +
            "(from <a href='https://gitbox.apache.org/repositories.json'>ASF Git repos</a>" +
            " and <a href='https://svn.apache.org/repos/asf/'>ASF SVN repos</a>)</font>:");

        ul = document.createElement('ul');
        for (var r in repos.sort()) {
            r = repos[r];
            var url = repositories[r];
            appendLiInnerHTML(ul, r + ": <a href='" + url + "'>" + url + "</a>");
        }
        obj.appendChild(ul);
    }
}

function buildCommitteePage() {
    var committeeId = document.location.search.substr(1);
    renderCommitteePage(committeeId);
}


// ------------ Projects listing ------------\\

function camelCase(str) {
    return str.replace(/^([a-z])(.+)$/, function(c,a,b) { return a.toUpperCase() + b.toLowerCase() } );
}

function committeeIcon() {
     return "<img src='images/committee.png' title='Committee' style='vertical-align: middle; padding: 2px;'/> ";
}

function projectIcon() {
    return "<img src='images/project.png' title='Project' style='vertical-align: middle; padding: 2px;'/> "
}

// ---- "New!" highlighting -------------------------------------------------
// A project is new for NEW_MONTHS months after its committee was established
// (committees.json 'established') or its podling started (podlings.json
// 'started'). Both are 'YYYY-MM' strings, so they compare as text.
var NEW_MONTHS = 6;

function newCutoff() {
    var d = new Date();
    d.setMonth(d.getMonth() - NEW_MONTHS);
    return d.toISOString().slice(0, 7);
}

function isNewDate(date) {
    return !!date && String(date).slice(0, 7) >= newCutoff();
}

function isNewCommittee(id) {
    return !!committees[id] && isNewDate(committees[id].established);
}

// project id as used in `projects`, e.g. 'fluss' or 'incubator-ossie'
function isNewProject(id) {
    var p = projects[id];
    if (!p) return false;
    if (p.pmc === 'incubator') {
        var pod = podlings[id.replace(/^incubator-/, '')];
        return !!pod && isNewDate(pod.started);
    }
    var c = committees[p.pmc];
    // only the committee's own project is new, not every sub-project it hosts
    return !!c && isNewDate(c.established) && (id === p.pmc || p.name === c.name);
}

function newBadge(isNew) {
    return isNew ? " <span class='pnew' title='Established in the last " + NEW_MONTHS + " months: new communities welcome newcomers!'>NEW!</span>" : "";
}

// Newest first: [{id, name, kind, since, href}] for the front-page box
function newProjectsList() {
    var list = [], id;
    for (id in committees) {
        if (isNewCommittee(id)) {
            list.push({id: id, name: committees[id].name, kind: 'Committee', since: committees[id].established,
                       href: 'committee.html?' + id});
        }
    }
    for (id in podlings) {
        if (isNewDate(podlings[id].started)) {
            list.push({id: id, name: podlings[id].name, kind: 'Incubating', since: podlings[id].started,
                       href: 'project.html?incubator-' + id});
        }
    }
    list.sort(function (a, b) { return a.since < b.since ? 1 : a.since > b.since ? -1 : (a.name < b.name ? -1 : 1); });
    return list;
}

function renderNewBox() {
    var box = document.getElementById('newbox');
    if (!box) return;
    // Graduated projects only: podlings are still incubating, not graduated
    var list = newProjectsList().filter(function (n) { return n.kind === 'Committee'; });
    if (!list.length) { box.style.display = 'none'; return; }
    var html = "<h3><span class='pnew pnew-big'>NEW!</span> Graduated in the last " + NEW_MONTHS + " months</h3><ul>";
    list.forEach(function (n) {
        html += "<li><a href='" + n.href + "'>" + n.name.replace(/^Apache /, '').replace(/&/g, '&amp;').replace(/</g, '&lt;') + "</a></li>";
    });
    box.innerHTML = html + "</ul>";
}

function committeeLink(id) {
    var committee = committees[id];
    return "<a href='committee.html?" + id + "'>" + committee.name + "</a>" + newBadge(isNewCommittee(id)) + " - " + committee.shortdesc;
}

function projectLink(id) {
    var project = projects[id];
    if (!project) {
        // not project id: perhaps committee id
        project = committees[id];
    }
    var tag = (project.status === 'retired') ? " <span class='pretired'>Retired</span>" : "";
    return "<a href='project.html?" + id + "'>" + project.name + "</a>" + tag + newBadge(projects[id] && isNewProject(id));
}

function projectDesc(id) {
    var project = projects[id];
    if (!project) return "";
    var desc = project.shortdesc || project.description || "";
    if (!desc) return "";
    // Truncate to ~120 chars at a word boundary
    if (desc.length > 120) {
        desc = desc.substr(0, 117).replace(/\s+\S*$/, '') + '…';
    }
    return " <span style='color:#666;font-size:0.9em'>— " + desc + "</span>";
}

function isMember(id) {
    return _(unixgroups['member']).indexOf(id) >= 0;
}

function sortProjects() {
    var projectsSortedX = [];
    var projectsSorted = [];
    for (i in projects) {
        projectsSortedX.push([i, compress_spaces(projects[i].name.toLowerCase())]);
    }
    // compare names (already lower-cased)
    projectsSortedX.sort(function(a,b) { return a[1] > b[1] ? 1 : a[1] < b[1] ? -1 : 0 })
    for (i in projectsSortedX) {
        projectsSorted.push(projectsSortedX[i][0]);
    }
    return projectsSorted;
}

// ------------ Grouping sub-projects ------------\\
// The release catalog lists every component a committee releases (100+ for
// Maven or Sling). In listings, show one main entry per committee and fold
// the rest into a collapsed "N more" sublist. Podlings are each their own group.

function groupKey(id) {
    var p = projects[id];
    return (p.pmc === 'incubator' || !p.pmc) ? id : p.pmc;
}

// The entry that represents a committee: the one keyed by the committee id,
// else the one with the most releases, else the shortest id.
function mainScore(id) {
    var p = projects[id];
    return [id === p.pmc ? 1 : 0, (p.release || []).length, -id.length];
}
function betterMain(a, b) {
    var x = mainScore(a), y = mainScore(b);
    for (var i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] > y[i];
    return false;
}

function projectItem(id, extra) {
    return projectIcon(projects[id].name) + projectLink(id) + projectDesc(id) + (extra ? extra(id) : "");
}

// Append ids to ul, grouped by committee: one main entry per committee
// (or podling) with the rest in a collapsed sublist. Used by every
// projects.html view. extra(id), if given, returns HTML appended to each item.
function appendGrouped(ul, ids, extra) {
    var groups = {}, order = [];
    ids.forEach(function (id) {
        var k = groupKey(id);
        if (!groups[k]) { groups[k] = []; order.push(k); }
        groups[k].push(id);
    });
    var mains = order.map(function (k) {
        var m = groups[k][0];
        groups[k].forEach(function (id) { if (betterMain(id, m)) m = id; });
        return [k, m];
    });
    // list by the main entry's name
    mains.sort(function (a, b) {
        var x = projects[a[1]].name.toLowerCase(), y = projects[b[1]].name.toLowerCase();
        return x < y ? -1 : x > y ? 1 : 0;
    });
    mains.forEach(function (km) {
        var k = km[0], m = km[1];
        var rest = groups[k].filter(function (id) { return id !== m; });
        var li = appendLiInnerHTML(ul, projectItem(m, extra));
        if (rest.length) {
            var c = committees[k];
            var det = document.createElement('details');
            det.innerHTML = "<summary style='cursor: pointer; color: #666; font-size: 0.9em;'>" + rest.length +
                " more from the " + (c ? c.name.replace(/^Apache /, '') : 'same') + " committee</summary>";
            var sub = document.createElement('ul');
            rest.forEach(function (id) { appendLiInnerHTML(sub, projectItem(id, extra)); });
            det.appendChild(sub);
            li.appendChild(det);
        }
    });
}

function renderProjectsByName() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    // Project list, sub-projects folded under their committee's main entry
    var ul = document.createElement('ul');
    appendGrouped(ul, projectsSorted);
    obj.appendChild(ul);
}

function renderProjectsByLanguage() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    // Compile Language array
    var lingos = [];
    var lcount = {};
    var i;
    var x;
    for (i in projects) {
        if (projects[i]['programming-language']) {
            var a = toArray(projects[i]['programming-language']);
            for (x in a) {
                a[x] = camelCase(a[x]);
                if (lingos.indexOf(a[x]) < 0) {
                    lingos.push(a[x]);
                    lcount[a[x]] = 0;
                }
                lcount[a[x]]++;
            }
        }
    }

    // Construct language list
    lingos.sort();
    var toc = document.createElement('p');
    var toch = document.createElement('h3');
    toch.textContent = 'TOC';
    toc.appendChild(toch);
    var ul = document.createElement('ul');

    var l;
    for (l in lingos) {
        var lang = lingos[l];
        var tocitem = document.createElement('a');
        tocitem.href="#" + lang;
        tocitem.innerHTML=lang;
        if (l > 0) { // divider
            toc.appendChild(document.createTextNode(', '));
        }
        toc.appendChild(tocitem);
        var li = document.createElement('li');
        li.innerHTML = "<h3><a id='" + lang + "'>" + lang + " (" + lcount[lang] + ")</a>"+linkToHere(lang)+":</h3>";
        var cul = document.createElement('ul');
        var inLang = projectsSorted.filter(function (id) {
            return toArray(projects[id]['programming-language'] || []).some(function (v) { return camelCase(v) == lang; });
        });
        appendGrouped(cul, inLang);
        li.appendChild(cul);
        ul.appendChild(li);
    }

    obj.appendChild(toc);
    obj.appendChild(ul);

    if (location.hash.length > 1) {
        setTimeout(function() { location.href = location.href;}, 250);
    }
}

function renderProjectsByCategory() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    var cats = [];
    var ccount = {};
    var i;
    for (i in projects) {
        if (projects[i].category) {
            var a = toArray(projects[i].category);
            var x;
            for (x in a) {
                x = a[x].toLowerCase(); // must agree with downcase below
                if (cats.indexOf(x) < 0) {
                            cats.push(x);
                            ccount[x] = 0;
                }
                ccount[x]++;
                }
        }
    }
    cats.sort();

    // Construct category list
    var toc = document.createElement('p');
    var toch = document.createElement('h3');
    toch.textContent = 'TOC';
    toc.appendChild(toch);
    var ul = document.createElement('ul');

    var l;
    for (l in cats) {
        var cat = cats[l];
        var tocitem = document.createElement('a');
        tocitem.href="#" + cat;
        tocitem.innerHTML=cat;
        if (l > 0) { // divider
            toc.appendChild(document.createTextNode(', '));
        }
        toc.appendChild(tocitem);
        var li = document.createElement('li');
        li.innerHTML = "<h3><a id='" + cat + "'>" + cat + " (" + ccount[cat] + ")</a>"+linkToHere(cat)+":</h3>";
        var cul = document.createElement('ul');
        var inCat = projectsSorted.filter(function (id) {
            return toArray(projects[id].category || []).some(function (v) { return v.toLowerCase() == cat; });
        });
        appendGrouped(cul, inCat);
        li.appendChild(cul);
        ul.appendChild(li);
    }

    obj.appendChild(toc);
    obj.appendChild(ul);

    if (location.hash.length > 1) {
        setTimeout(function() { location.href = location.href;}, 250);
    }
}

function renderProjectsByNumber() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    // committer count per project (projects sharing a unix group share a count)
    var size = {};
    projectsSorted.forEach(function (id) {
        var g = projectIdToUnixGroup(id);
        if (unixgroups[g] && id !== 'incubator') size[id] = unixgroups[g].length;
    });
    var lens = _.uniq(_.values(size)).sort(function (a, b) { return b - a; });

    var counts = function (id) {
        var g = projectIdToUnixGroup(id);
        var html = ": " + unixgroups[g].length + " committers";
        if (unixgroups[g + '-pmc']) html += ", " + unixgroups[g + '-pmc'].length + " PMC members";
        return html;
    };

    var ul = document.createElement('ul');
    lens.forEach(function (len) {
        appendGrouped(ul, projectsSorted.filter(function (id) { return size[id] === len; }), counts);
    });
    obj.appendChild(ul);
}

function renderProjectsByCommittee() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    var ul = document.createElement('ul');
    for (var lpmc in committees) {
        var ids = projectsSorted.filter(function (id) { return projects[id].pmc == lpmc; });
        var li = document.createElement('li');
        var cul = document.createElement('ul');
        if (ids.length == 0 && lpmc != 'labs') {
            // committee with no catalog entry: link to its default project page
            appendLiInnerHTML(cul, projectIcon(committees[lpmc].name) + "<a href='project.html?" + lpmc + "'>" + committees[lpmc].name + "</a>");
        } else {
            appendGrouped(cul, ids);
        }
        var n = ids.length;
        li.innerHTML = "<h3>" + committeeIcon() + "<a id='" + lpmc + "' href='committee.html?" + lpmc + "'>" +
            committees[lpmc].name + " Committee</a>" + (n > 1 ? " (" + n + ")" : "") + ":</h3>";
        li.appendChild(cul);
        ul.appendChild(li);
    }
    obj.appendChild(ul);

    if (location.hash.length > 1) {
        setTimeout(function() { location.href = location.href;}, 250);
    }
}


function projectDesc(id) {
    var project = projects[id];
    if (!project) return "";
    var desc = project.shortdesc || project.description || "";
    if (!desc) return "";
    // Truncate to ~120 chars at a word boundary
    if (desc.length > 120) {
        desc = desc.substr(0, 117).replace(/\s+\S*$/, '') + '…';
    }
    return " <span style='color:#666;font-size:0.9em'>— " + desc + "</span>";
}

function isMember(id) {
    return _(unixgroups['member']).indexOf(id) >= 0;
}

function sortProjects() {
    var projectsSortedX = [];
    var projectsSorted = [];
    for (i in projects) {
        projectsSortedX.push([i, compress_spaces(projects[i].name.toLowerCase())]);
    }
    // compare names (already lower-cased)
    projectsSortedX.sort(function(a,b) { return a[1] > b[1] ? 1 : a[1] < b[1] ? -1 : 0 })
    for (i in projectsSortedX) {
        projectsSorted.push(projectsSortedX[i][0]);
    }
    return projectsSorted;
}

// ------------ Grouping sub-projects ------------\\
// The release catalog lists every component a committee releases (100+ for
// Maven or Sling). In listings, show one main entry per committee and fold
// the rest into a collapsed "N more" sublist. Podlings are each their own group.

function groupKey(id) {
    var p = projects[id];
    return (p.pmc === 'incubator' || !p.pmc) ? id : p.pmc;
}

// The entry that represents a committee: the one keyed by the committee id,
// else the one with the most releases, else the shortest id.
function mainScore(id) {
    var p = projects[id];
    return [id === p.pmc ? 1 : 0, (p.release || []).length, -id.length];
}
function betterMain(a, b) {
    var x = mainScore(a), y = mainScore(b);
    for (var i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] > y[i];
    return false;
}

function projectItem(id, extra) {
    return projectIcon(projects[id].name) + projectLink(id) + projectDesc(id) + (extra ? extra(id) : "");
}

// Append ids to ul, grouped by committee: one main entry per committee
// (or podling) with the rest in a collapsed sublist. Used by every
// projects.html view. extra(id), if given, returns HTML appended to each item.
function appendGrouped(ul, ids, extra) {
    var groups = {}, order = [];
    ids.forEach(function (id) {
        var k = groupKey(id);
        if (!groups[k]) { groups[k] = []; order.push(k); }
        groups[k].push(id);
    });
    var mains = order.map(function (k) {
        var m = groups[k][0];
        groups[k].forEach(function (id) { if (betterMain(id, m)) m = id; });
        return [k, m];
    });
    // list by the main entry's name
    mains.sort(function (a, b) {
        var x = projects[a[1]].name.toLowerCase(), y = projects[b[1]].name.toLowerCase();
        return x < y ? -1 : x > y ? 1 : 0;
    });
    mains.forEach(function (km) {
        var k = km[0], m = km[1];
        var rest = groups[k].filter(function (id) { return id !== m; });
        var li = appendLiInnerHTML(ul, projectItem(m, extra));
        if (rest.length) {
            var c = committees[k];
            var det = document.createElement('details');
            det.innerHTML = "<summary style='cursor: pointer; color: #666; font-size: 0.9em;'>" + rest.length +
                " more from the " + (c ? c.name.replace(/^Apache /, '') : 'same') + " committee</summary>";
            var sub = document.createElement('ul');
            rest.forEach(function (id) { appendLiInnerHTML(sub, projectItem(id, extra)); });
            det.appendChild(sub);
            li.appendChild(det);
        }
    });
}

function renderProjectsByName() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    // Project list, sub-projects folded under their committee's main entry
    var ul = document.createElement('ul');
    appendGrouped(ul, projectsSorted);
    obj.appendChild(ul);
}

function renderProjectsByLanguage() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    // Compile Language array
    var lingos = [];
    var lcount = {};
    var i;
    var x;
    for (i in projects) {
        if (projects[i]['programming-language']) {
            var a = toArray(projects[i]['programming-language']);
            for (x in a) {
                a[x] = camelCase(a[x]);
                if (lingos.indexOf(a[x]) < 0) {
                    lingos.push(a[x]);
                    lcount[a[x]] = 0;
                }
                lcount[a[x]]++;
            }
        }
    }

    // Construct language list
    lingos.sort();
    var toc = document.createElement('p');
    var toch = document.createElement('h3');
    toch.textContent = 'TOC';
    toc.appendChild(toch);
    var ul = document.createElement('ul');

    var l;
    for (l in lingos) {
        var lang = lingos[l];
        var tocitem = document.createElement('a');
        tocitem.href="#" + lang;
        tocitem.innerHTML=lang;
        if (l > 0) { // divider
            toc.appendChild(document.createTextNode(', '));
        }
        toc.appendChild(tocitem);
        var li = document.createElement('li');
        li.innerHTML = "<h3><a id='" + lang + "'>" + lang + " (" + lcount[lang] + ")</a>"+linkToHere(lang)+":</h3>";
        var cul = document.createElement('ul');
        var inLang = projectsSorted.filter(function (id) {
            return toArray(projects[id]['programming-language'] || []).some(function (v) { return camelCase(v) == lang; });
        });
        appendGrouped(cul, inLang);
        li.appendChild(cul);
        ul.appendChild(li);
    }

    obj.appendChild(toc);
    obj.appendChild(ul);

    if (location.hash.length > 1) {
        setTimeout(function() { location.href = location.href;}, 250);
    }
}

function renderProjectsByCategory() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    var cats = [];
    var ccount = {};
    var i;
    for (i in projects) {
        if (projects[i].category) {
            var a = toArray(projects[i].category);
            var x;
            for (x in a) {
                x = a[x].toLowerCase(); // must agree with downcase below
                if (cats.indexOf(x) < 0) {
                            cats.push(x);
                            ccount[x] = 0;
                }
                ccount[x]++;
                }
        }
    }
    cats.sort();

    // Construct category list
    var toc = document.createElement('p');
    var toch = document.createElement('h3');
    toch.textContent = 'TOC';
    toc.appendChild(toch);
    var ul = document.createElement('ul');

    var l;
    for (l in cats) {
        var cat = cats[l];
        var tocitem = document.createElement('a');
        tocitem.href="#" + cat;
        tocitem.innerHTML=cat;
        if (l > 0) { // divider
            toc.appendChild(document.createTextNode(', '));
        }
        toc.appendChild(tocitem);
        var li = document.createElement('li');
        li.innerHTML = "<h3><a id='" + cat + "'>" + cat + " (" + ccount[cat] + ")</a>"+linkToHere(cat)+":</h3>";
        var cul = document.createElement('ul');
        var inCat = projectsSorted.filter(function (id) {
            return toArray(projects[id].category || []).some(function (v) { return v.toLowerCase() == cat; });
        });
        appendGrouped(cul, inCat);
        li.appendChild(cul);
        ul.appendChild(li);
    }

    obj.appendChild(toc);
    obj.appendChild(ul);

    if (location.hash.length > 1) {
        setTimeout(function() { location.href = location.href;}, 250);
    }
}

function renderProjectsByNumber() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    // committer count per project (projects sharing a unix group share a count)
    var size = {};
    projectsSorted.forEach(function (id) {
        var g = projectIdToUnixGroup(id);
        if (unixgroups[g] && id !== 'incubator') size[id] = unixgroups[g].length;
    });
    var lens = _.uniq(_.values(size)).sort(function (a, b) { return b - a; });

    var counts = function (id) {
        var g = projectIdToUnixGroup(id);
        var html = ": " + unixgroups[g].length + " committers";
        if (unixgroups[g + '-pmc']) html += ", " + unixgroups[g + '-pmc'].length + " PMC members";
        return html;
    };

    var ul = document.createElement('ul');
    lens.forEach(function (len) {
        appendGrouped(ul, projectsSorted.filter(function (id) { return size[id] === len; }), counts);
    });
    obj.appendChild(ul);
}

function renderProjectsByCommittee() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var projectsSorted = sortProjects();

    var dcount = {};
    for (var committee in committees) {
        dcount[committee] = 0;
    }
    for (var project in projects) {
        project = projects[project];
        if (committees[project.pmc]) {
            dcount[project.pmc]++;
        }
    }

    // Construct pmc list
    var ul = document.createElement('ul');

    var lpmc;
    for (lpmc in committees) {
        var c = dcount[lpmc];
        var li = document.createElement('li');
        var cul = document.createElement('ul');
        if (c == 0 && lpmc != 'labs') {
            appendLiInnerHTML(cul, projectIcon(committees[lpmc].name) + "<a href='project.html?" + lpmc + "'>" + committees[lpmc].name + "</a>");
            c = 1;
        } else {
            var i;
            for (i in projectsSorted) {
                i = projectsSorted[i];
                var project = projects[i];
                if (committees[project.pmc]) {
                    var xlpmc = project.pmc;
                    if (xlpmc == lpmc) {
                        if (project.doap || project.source === 'release-catalog') {
                            appendLiInnerHTML(cul, projectIcon(project.name) + projectLink(i) + projectDesc(i));
                        } else {
                            c=0;
                            var addMsg = "not yet in the <a href='https://releases.apache.org/' target='_blank'>Apache Trusted Releases</a> catalog";
                            if (xlpmc == 'incubator') {
                                appendLiInnerHTML(cul, "<b>"+ project.name + ": " + addMsg + "</b>");
                            } else {
                                appendLiInnerHTML(cul, "<b>Project data " + addMsg + "</b>");
                            }
                        }
                    }
                }
            }
        }
        li.innerHTML = "<h3>" + committeeIcon() + "<a id='" + lpmc + "' href='committee.html?"+ lpmc + "'>" + committees[lpmc].name + " Committee</a>" + (c!=1?(" (" + c + ")"):"") + (c>0?":": "") + "</h3>";
        li.appendChild(cul);
        ul.appendChild(li);
    }

    obj.appendChild(ul);

    if (location.hash.length > 1) {
        setTimeout(function() { location.href = location.href;}, 250);
    }
}

function buildProjectsList() {
    var params = document.location.search.substr(1).split('&');
    var cat = params[0];
    showRetired = params.indexOf('retired') > 0;
    // projects.html?search=<text>: arrived from the search box on a page
    // without projects.js (see checkKeyPress in script.js)
    if (cat.indexOf('search=') === 0) {
        var q = decodeURIComponent(cat.substr(7).replace(/\+/g, ' '));
        preloadEverything(function () { searchProjects(q); });
        return;
    }
    var types = {
        'name': [ 'name', renderProjectsByName ],
        'language': [ 'language', renderProjectsByLanguage ],
        'category': [ 'category', renderProjectsByCategory ],
        'number': [ 'number of committers', renderProjectsByNumber ],
        'pmc': [ 'Committee', renderProjectsByCommittee ],
        'committee': [ 'Committee', renderProjectsByCommittee ]
    }
    if ((cat.length == 0) || !(cat in types)) {
        cat = "name";
    }

    var type = types[cat];
    var obj = document.getElementById('title');
    var toggleUrl = "projects.html?" + cat + (showRetired ? "" : "&retired") + document.location.hash;
    obj.innerHTML = "<h1>Projects by " + type[0] + ":</h1>" +
        "<p><label style='cursor: pointer;'><input type='checkbox' " + (showRetired ? "checked " : "") +
        "onclick=\"location.href='" + toggleUrl + "'\"> Show retired projects</label></p>";

    preloadEverything(type[1]);
}

function compress_spaces(s) {
    return s.replace(/ +/g, ' ');
}

function sortCommittees() {
    var committeesSortedX = [];
    var committeesSorted = [];
    for (i in committees) {
        committeesSortedX.push([i, committees[i].name.toLowerCase()]);
    }
    // compare names (already lower-cased)
    committeesSortedX.sort(function(a,b) { return a[1] > b[1] ? 1 : a[1] < b[1] ? -1 : 0 })
    for (i in committeesSortedX) {
        committeesSorted.push(committeesSortedX[i][0]);
    }
    return committeesSorted;
}

// Project logo, referenced (not copied) from https://www.apache.org/logos/.
// Tries each id in turn (e.g. the sub-project's own key, then its PMC) and
// hides itself if none has a logo.
function logoImg(ids) {
    var urls = [];
    ids.forEach(function (id) {
        if (id && urls.indexOf(id) < 0) urls.push(id);
    });
    urls = urls.map(function (id) { return "https://www.apache.org/logos/res/" + encodeURIComponent(id) + "/default.png"; });
    if (!urls.length) return "";
    return "<img class='projlogo' src='" + urls[0] + "' data-fallbacks='" + urls.slice(1).join(' ') + "' alt=''" +
           " style='float: right; max-height: 80px; max-width: 240px; margin: 0 0 10px 15px;'" +
           " onerror=\"var f=(this.dataset.fallbacks||'').split(' ').filter(Boolean); if (f.length) { this.dataset.fallbacks=f.slice(1).join(' '); this.src=f[0]; } else { this.style.display='none'; }\">";
}

// Retired committees have no committee page here; link to their Attic page instead
function retiredCommitteeLink(id) {
    var c = retiredCommittees[id];
    return "<a href='https://attic.apache.org/projects/" + id + ".html' target='_blank'>" + c.name + "</a>" +
           " <span class='pretired'>Retired" + (c.retired ? " " + c.retired : "") + "</span>";
}

// Is this retired-committee entry really a current committee under another id?
// (e.g. committees-retired.json has "apachetraining" while the live one is "training")
function isStillCurrent(id) {
    if (committees[id]) return true;
    var norm = function (n) { return (n || '').toLowerCase().replace(/^(apache )+/, '').replace(/[^a-z0-9]/g, ''); };
    var n = norm(retiredCommittees[id] && retiredCommittees[id].name);
    for (var c in committees) {
        if (norm(committees[c].name) === n) return true;
    }
    return false;
}

// committees.html '&retired' toggle
function retiredToggle(cat) {
    var url = "committees.html?" + cat + (showRetired ? "" : "&retired") + document.location.hash;
    return "<p><label style='cursor: pointer;'><input type='checkbox' " + (showRetired ? "checked " : "") +
           "onclick=\"location.href='" + url + "'\"> Show retired committees</label></p>";
}

function renderCommitteesByName() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";
    var committeesSorted = sortCommittees();

    // Committee list
    var ul = document.createElement('ul');
    var i;
    var rows = [];
    for (i in committeesSorted) {
        var id = committeesSorted[i];
        rows.push([committees[id].name.toLowerCase(), committeeIcon() + committeeLink(id)]);
    }
    if (showRetired) {
        for (var r in retiredCommittees) {
            if (isStillCurrent(r)) continue;
            rows.push([(retiredCommittees[r].name || r).toLowerCase(), committeeIcon() + retiredCommitteeLink(r)]);
        }
        rows.sort(function (a, b) { return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0; });
    }
    for (i = 0; i < rows.length; i++) {
        appendLiInnerHTML(ul, rows[i][1]);
    }
    obj.appendChild(ul);
}

function renderCommitteesByDate() {
    var obj = document.getElementById('list');
    obj.innerHTML = "";

    var dates = [];
    var dcount = {};
    var i;
    var pool = [];
    for (i in committees) pool.push(committees[i]);
    if (showRetired) {
        for (i in retiredCommittees) if (!isStillCurrent(i)) pool.push(retiredCommittees[i]);
    }
    for (i = 0; i < pool.length; i++) {
        var date = pool[i].established;
        if (!date) continue;
        if (dates.indexOf(date) < 0) {
            dates.push(date);
            dcount[date] = 0;
        }
        dcount[date]++;
    }
    dates.sort()

    // Construct date list
    var ul = document.createElement('ul');

    var l;
    for (l in dates) {
        var date = dates[l];
        var li = document.createElement('li');
        li.innerHTML = "<h3><a id='" + date + "'>" + date + " (" + dcount[date] + ")</a>:</h3>";
        var cul = document.createElement('ul');
        var i;
        var inDate = pool.filter(function (c) { return c.established == date; });
        inDate.sort(function (a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; });
        for (var k = 0; k < inDate.length; k++) {
            var c = inDate[k];
            appendLiInnerHTML(cul, committeeIcon() + (committees[c.id] ? committeeLink(c.id) : retiredCommitteeLink(c.id)));
        }
        li.appendChild(cul);
        ul.appendChild(li);
    }

    obj.appendChild(ul);

    if (location.hash.length > 1) {
        setTimeout(function() { location.href = location.href;}, 250);
    }
}

function buildCommitteesList() {
    var params = document.location.search.substr(1).split('&');
    var cat = params[0];
    showRetired = params.indexOf('retired') > 0;
    var types = {
        'name': [ 'name', renderCommitteesByName ],
        'date': [ 'founding date', renderCommitteesByDate ]
    }
    if ((cat.length == 0) || !(cat in types)) {
        cat = "name";
    }

    var type = types[cat];
    var obj = document.getElementById('title');
    obj.innerHTML = "<h1>Committees by " + type[0] + ":</h1>" + retiredToggle(cat);

    preloadEverything(type[1]);
}


// Rendering project list using DataTables instead of the usual stuff:
function buildProjectListAsTable(json) {
    var arr = [];
    for (p in projects) {
        var project = projects[p];

        // Get name of PMC
        var pmc = committees[project.pmc] ? committees[project.pmc].name : "Unknown";

        // Get project type
        var type = "Sub-Project";
        var shortp = p.split("-")[0];
        if (unixgroups[shortp]) {
            type = "TLP";
            if ((!committeesByName[project.name] && committees[project.pmc]) || project.name.match(/incubating/i)) {
                type = "Sub-project";
            }
        } else {
            type = "Retired";
        }

        if (project.podling || project.name.match(/incubating/i)) {
            type = "Podling";
            pmc = "Apache Incubator";
        }

        // Programming language
        var pl = project['programming-language'] ? toArray(project['programming-language']).join(', ') : "Unknown";

        // Shove the result into a row
        arr.push([ p, project.name + newBadge(isNewProject(p)), type, pmc, pl, Array.isArray(project.category) ? project.category.join(', ') : project.category])
    }

    // Construct the data table
    $('#contents').html( '<table cellpadding="0" cellspacing="0" border="0" class="display" id="projectlist"></table>' );

    $('#projectlist').dataTable( {
        "data": arr,
        "columns": [
            { "title": "ID", "visible": false },
            { "title": "Name" },
            { "title": "Type" },
            { "title": "PMC" },
            { "title": "Programming Language(s)" },
            { "title": "Category" }
        ],
        "fnRowCallback": function( nRow, aData, iDisplayIndex, iDisplayIndexFull) {
                    jQuery(nRow).attr('id', aData[0]);
                    jQuery(nRow).css("cursor", "pointer");
                    return nRow;
                }
    } );

    $('#projectlist tbody').on('click', 'tr', function () {
        var name = $(this).attr('id');
        location.href = "project.html?" + name
    } );
}


function isCommittee(name) {
    return committeesByName[name];
}

// ------------ Front page rendering ------------\\

function update_id(id, val) {
    var obj = document.getElementById(id);
    if (obj) {
        obj.innerHTML = val;
    }
}
function renderFrontPage() {
    var numcommittees = 0;
    var i;
    for (i in committees) numcommittees++;
    var curPodlings = 0;
    for (i in podlings) curPodlings++;

    // The projects list contains 1 entry for each podling, as well as 1 entry for each
    // release-catalog entry. Each podling relates to a single project, but a PMC may have
    // one or more projects. Committees with no catalog entry are counted as one project each.

    var projectsWithDoaps = {}; // ids of projects which have registered DOAPS
    var numProjects = 0; // total projects run by active PMCs
    for (j in projects) {
        i = projects[j];
        projectsWithDoaps[i.pmc] = 1; // which projects have got DOAPs
        if (i.pmc != 'attic' && i.pmc != 'incubator') {
            numProjects++; // found a project run by an active PMC (not podling or retired)
        }
    }
    var numprojectsWithDoaps = 0; // how many projects have registered DOAPs
    for (i in projectsWithDoaps) numprojectsWithDoaps++;
    numProjects += (numcommittees - numprojectsWithDoaps); // Add in projects without DOAPs
    var obj = document.getElementById('details');
    if (urlErrors.length > 0) {
        obj.innerHTML += "<p><span style='color: red'><b>Warning: could not load: "+urlErrors.join(', ')+"</b></span></p>"
    }
    update_id('loading', ''); // clear the loading messages
    // N.B. These ids must agree with the 'details' div in index.html
    update_id('committees', numcommittees);
    update_id('projects', numProjects);
    update_id('podlings', curPodlings);
    renderNewBox();
    // The history charts are on graphs.html (buildTimelines); the front
    // page shows the metro map instead (metro/metro.js).
}

// graphs.html: account creation, committee and podling history, languages
function buildTimelines() {
    buildTimelines2();
    preloadEverything(function () {
        update_id('loading', '');
        renderCommitteeEvolution();
        renderPodlingsEvolution();
        renderLanguageChart();
    });
}


// ------------ Chart functions ------------\\

function htmlListTooltip(date,name,values) {
    return '<div style="padding:8px 8px 8px 8px;"><b>' + date + '</b>'
        + '<br/><b>' + values.length + '</b> ' + name + ((values.length > 1) ? 's:':':')
        + ((values.length > 0) ? '<br/>- '+values.join('<br/>- '):'')
        + '</div>';
}

function renderCommitteeEvolution() {
    var evo = {}; // 'year-month' -> { established: [], retired: [] }
    // init evo with empty content for the whole period
    var maxYear = new Date().getFullYear();
    for (var year = 1995; year <= maxYear; year++) {
        var maxMonth = (year < maxYear) ? 12 : (new Date().getMonth() + 1);
        for (var month = 1; month <= maxMonth; month++) {
            var key = year + '-' + (month < 10 ? '0':'') + month;
            evo[key] = { 'established': [], 'retired': [] };
        }
    }
    // add current committees
    var c;
    for (c in committees) {
        c = committees[c];
        if (evo[c.established]) {
            evo[c.established]['established'].push(c);
        } else {
            console.log(c.id + ": " + c.established + " is off(?!)");
        }
    }
    // add retired committees
    for (c in retiredCommittees) {
        c = retiredCommittees[c];
        if (evo[c.established] && evo[c.retired]) {
            evo[c.established]['established'].push(c);
            evo[c.retired]['retired'].push(c);

        } else {
            console.log(c.id + ": " + c.established + " or " + c.retired + " is off(?!)");
        }
    }
    // compute data
    var data = [];
    var cur = 0;
    var d;
    for (d in evo) {
        var established = evo[d]['established'];
        var retired = evo[d]['retired'];
        var estDisplay = [];
        for (c in established) {
            c = established[c];
            estDisplay.push(c.name + ((c.id in retiredCommittees) ? ' (retired ' + retiredCommittees[c.id]['retired'] + ')':''));
        }
        var retDisplay = [];
        for (c in retired) {
            c = retired[c];
            retDisplay.push(c.name + ' (established ' + c['established'] + ')');
        }
        cur += established.length - retired.length;
        data.push([d, established.length, htmlListTooltip(d, 'new committee', estDisplay), -1*retired.length, htmlListTooltip(d, 'retired committee', retDisplay), cur]);
    }
    //narr.sort(function(a,b) { return (b[1] - a[1]) });

    // ================= echarts start ==================
    
    var chartDom = document.createElement('div');

    document.getElementById('details').appendChild(chartDom);
    var myChart = echarts.init(chartDom, null, {width: 1160, height: 320});

    var months = []; // x-axis
    var newPMCs = [];
    var retired = [];
    var current = [];

    // pre-generated tooltips
    var tips = [[],[],[]]; // indexed by series index and data index

    // extract the data for echarts
    for (d in data) {
        var e = data[d];
        months.push(e[0]);
        newPMCs.push(e[1]);
        tips[0].push(e[2]);
        retired.push(e[3]);
        tips[1].push(e[4]);
        current.push(e[5]);
    }
    var option = {
        title: {
            text: "Evolution of Committees (also called PMCs or Top Level Projects)",
            left: 125, // should agree with left below
        },
        legend: {
            top: 25, // so does not overwrite title
            left: 125, // should agree with left above
        },
        tooltip: {
            type: 'item',
            formatter: function(obj) {
                if (obj.seriesName == 'Current committees') {
                    return `<b>${obj.name}</b><br/><br/>Current committees: <b>${obj.value}</b>`;
                }
                var idx = parseInt(obj.dataIndex);
                var sidx = parseInt(obj.seriesIndex);
                var value = tips[sidx][idx];
                return value;
            }
        },
        xAxis: [
            {
                type: 'category',
                axisTick: {
                    alignWithLabel: true
                },
                axisLabel: {
                    rotate: 30
                },
                data: months
            }
        ],
        yAxis: [
            {
                type: 'value',
                name: 'Change in states',
                nameTextStyle: {
                    fontStyle: 'italic',
                    fontSize: 15,
                },
                axisLabel: {
                    customValues: [-3, 0, 3, 6, 9],            
                },
                nameLocation: 'middle',
                nameGap: 50,
                min: -3,
                max: 9,
            },
            {
                type: 'value',
                name: 'Current number of committees',
                nameTextStyle: {
                    fontStyle: 'italic',
                    fontSize: 15,
                },
                nameLocation: 'middle',
                nameGap: 50,
                min: 0,
                max: 300,
                position: 'right',
            }
        ],
        series: [
            {
                name: 'New committees',
                type: 'bar',
                stack: 'Total',
                yAxisIndex: 0,
                data: newPMCs
            },
            {
                name: 'Retired commitees',
                type: 'bar',
                barWidth: 1, // must be on last bar series
                stack: 'Total',
                yAxisIndex: 0,
                data: retired
            },
            {
                name: 'Current committees',
                type: 'line',
                showAllSymbol: true, // ensure all points have tooltips
                itemStyle: {
                    opacity: 0 // don't want circles showing
                },
                yAxisIndex: 1,
                data: current
            }
        ],

        // Same colours as Google charts
        color: ['#3366CC', '#DC3912', '#FF9900']
    };
    myChart.setOption(option);

    // ================= echarts end ==================

}

function renderPodlingsEvolution(obj) {
    var evo = {}; // 'year-month' -> { started: [], graduated: [], retired: [] }
    // init evo with empty content for the whole period
    var maxYear = new Date().getFullYear();
    for (var year = 2003; year <= maxYear; year++) {
        var maxMonth = (year < maxYear) ? 12 : (new Date().getMonth() + 1);
        for (var month = 1; month <= maxMonth; month++) {
            var key = year + '-' + (month < 10 ? '0':'') + month;
            evo[key] = { 'started': [], 'graduated': [], 'retired': [] };
        }
    }
    // add current podlings
    var p;
    for (p in podlings) {
        p = podlings[p];
        if (p['podling']) {
            evo[p.started]['started'].push(p);
        }
    }
    // add podlings history
    for (p in podlingsHistory) {
        p = podlingsHistory[p];
        evo[p.started]['started'].push(p);
        evo[p.ended][p.status].push(p);
    }
    // compute data
    var data = [];
    var cur = 0;
    var d;
    for (d in evo) {
        var started = evo[d]['started'];
        var graduated = evo[d]['graduated'];
        var retired = evo[d]['retired'];
        var startedDisplay = [];
        for (p in started) {
            p = started[p];
            startedDisplay.push(p.name + (p['ended'] ? ' (' + p.status + ' ' + p.ended + ')':''));
        }
        var graduatedDisplay = [];
        for (p in graduated) {
            p = graduated[p];
            graduatedDisplay.push(p.name + ' (started ' + p.started + ')');
        }
        var retiredDisplay = [];
        for (p in retired) {
            p = retired[p];
            retiredDisplay.push(p.name + ' (started ' + p.started + ')');
        }
        cur += started.length - graduated.length - retired.length;
        data.push([d, started.length, htmlListTooltip(d, 'new podling', startedDisplay),
            -1*graduated.length, htmlListTooltip(d, 'graduated podling', graduatedDisplay),
            -1*retired.length, htmlListTooltip(d, 'retired podling', retiredDisplay), cur]);
    }
    //narr.sort(function(a,b) { return (b[1] - a[1]) });

    // ================= echarts start ==================
    
    var chartDom = document.createElement('div');

    document.getElementById('details').appendChild(chartDom);
    var myChart = echarts.init(chartDom, null, {width: 1160, height: 320});

    var months = []; // x-axis
    var newPods = [];
    var retired = [];
    var graduated = [];
    var current = [];

    // pre-generated tooltips
    var tips = [[],[],[]]; // indexed by series index and data index

    // extract the data for echarts
    for (d in data) {
        var e = data[d];
        months.push(e[0]);
        newPods.push(e[1]);
        tips[0].push(e[2]);
        graduated.push(e[3]);
        tips[1].push(e[4]);
        retired.push(e[5]);
        tips[2].push(e[6]);
        current.push(e[7]);
    }
    var option = {
        title: {
            text: "Evolution of Incubating projects ('podlings')",
            left: 125, // should agree with left below
        },
        legend: {
            top: 25, // so does not overwrite title
            left: 125, // should agree with left above
        },
        tooltip: {
            type: 'item',
            formatter: function(obj) {
                if (obj.seriesName == 'Current podlings') {
                    return `<b>${obj.name}</b><br/><br/>Current podlings: <b>${obj.value}</b>`;
                }
                var idx = parseInt(obj.dataIndex);
                var sidx = parseInt(obj.seriesIndex);
                var value = tips[sidx][idx];
                return value;
            }
        },
        xAxis: [
            {
                type: 'category',
                axisTick: {
                    alignWithLabel: true
                },
                axisLabel: {
                    rotate: 30
                },
                data: months
            }
        ],
        yAxis: [
            {
                type: 'value',
                name: 'Change in states',
                nameTextStyle: {
                    fontStyle: 'italic',
                    fontSize: 15,
                },
                axisLabel: {
                    customValues: [-6,-3,0,3,6],            
                },
                nameLocation: 'middle',
                nameGap: 50,
                min: -9,
                max: 6,
            },
            {
                type: 'value',
                name: 'Current number of podlings',
                nameTextStyle: {
                    fontStyle: 'italic',
                    fontSize: 15,
                },
                nameLocation: 'middle',
                nameGap: 50,
                min: 0,
                max: 80,
                position: 'right',
            }
        ],
        series: [
            {
                name: 'New podlings',
                type: 'bar',
                stack: 'Total',
                yAxisIndex: 0,
                data: newPods
            },
            {
                name: 'Graduated podlings',
                type: 'bar',
                stack: 'Total',
                yAxisIndex: 0,
                data: graduated
            },
            {
                name: 'Retired podlings',
                type: 'bar',
                stack: 'Total',
                yAxisIndex: 0,
                data: retired
            },
            {
                name: 'Current podlings',
                type: 'line',
                showAllSymbol: true, // ensure all points have tooltips
                itemStyle: {
                    opacity: 0 // don't want circles showing
                },
                yAxisIndex: 1,
                data: current
            }
        ],

        // Same colours as Google charts
        color: ['#3366CC', '#109618', '#DC3912', '#FF9900']
    };
    myChart.setOption(option);

    // ================= echarts end ==================

}

function renderLanguageChart() {
    var obj = document.getElementById('details');

    // Languages
    var lingos = [];
    var lcount = {};
    for (var i in projects) {
        i = projects[i];
        if (i['programming-language']) {
            var a = toArray(i['programming-language']);
            for (var x in a) {
                x = a[x];
                if (lingos.indexOf(x) < 0) {
                    lingos.push(x);
                    lcount[x] = 0;
                }
                lcount[x]++;
            }
        }
    }


    var narr = [];
    for (i in lingos) {
        var lang = lingos[i];
        narr.push([lang, lcount[lang], 'Click here to view declared projects using ' + lang]);
    }
    narr.sort(function(a,b) { return (b[1] - a[1]) });

    // ================= echarts start ==================

    var chartDom1 = document.createElement('div');

    document.getElementById('details').appendChild(chartDom1);
    var myChart1 = echarts.init(chartDom1, null, {width: 800, height: 400});

    const leg1 = [];
    const num1 = [];
    for (i in narr) {
        leg1.push(narr[i][0]);
        num1.push({name: narr[i][0], value: narr[i][1]});
    }

    var option = {
    title: {
        text: 'Language distribution (click on a language to view declared projects using it)',
        textStyle: {
            fontSize: 15
        },
        left: 130
    },
    tooltip: {
        trigger: 'item',
        // formatter: '{a} {b} ({d}%)'
    },
    legend: {
        type: 'scroll',
        orient: 'vertical',
        right: 10,
        top: 30,
        bottom: 300,
        data: leg1
    },
    series: [
        {
            name: 'Click here to view declared projects using ',
            type: 'pie',
            radius: '65%',
            center: ['50%', '50%'],
            data: num1,
            label: {
                position: 'inner',
                textStyle: {
                    fontSize: 15
                },
                formatter: function(obj) {
                    if (obj.percent > 8) {
                        return Math.round(obj.percent*10)/10 + '%'; // round to one decimal point                        
                    } else {
                        return '';
                    }
                }
            }
        }
    ]
    };

    myChart1.setOption(option);
    myChart1.on('click', function(params) {
        var name = params.data.name;
        window.location.href = 'projects.html?language#'+ name;
    });

    // ================= echarts end ====================

    // Categories
    var cats = [];
    var ccount = {};
    for (i in projects) {
        i = projects[i];
        if (i.category) {
            var a = toArray(i.category);
            for (x in a) {
                if (cats.indexOf(a[x]) < 0) {
                    cats.push(a[x]);
                    ccount[a[x]] = 0;
                }
                ccount[a[x]]++;
            }
        }
    }


    var carr = [];
    for (i in cats) {
        var cat = cats[i];
        carr.push([cat, ccount[cat], 'Click here to view declared projects in the ' + cat + ' category'])
    }
    carr.sort(function(a,b) { return (b[1] - a[1]) });

    // ================= echarts start ==================

    var chartDom2 = document.createElement('div');

    document.getElementById('details').appendChild(chartDom2);
    var myChart2 = echarts.init(chartDom2, null, {width: 800, height: 400});

    const leg2 = [];
    const num2 = [];
    for (i in carr) {
        leg2.push(carr[i][0]);
        num2.push({name: carr[i][0], value: carr[i][1]});
    }

    var option = {
    title: {
        text: 'Categories (click on a category to view declared projects within it)',
        textStyle: {
            fontSize: 15
        },
        left: 130
    },
    tooltip: {
        trigger: 'item',
    },
    legend: {
        type: 'scroll',
        orient: 'vertical',
        right: 10,
        top: 30,
        bottom: 300,
        data: leg2
    },
    series: [
        {
            name: 'Click here to view declared projects in category ',
            type: 'pie',
            radius: '65%',
            center: ['50%', '50%'],
            data: num2,
            label: {
                position: 'inner',
                textStyle: {
                    fontSize: 15
                },
                formatter: function(obj) {
                    if (obj.percent > 8) {
                        return Math.round(obj.percent*10)/10 + '%'; // round to one decimal point                        
                    } else {
                        return '';
                    }
                }
            }
        }
    ]
    };

    myChart2.setOption(option);
    myChart2.on('click', function(params) {
        var name = params.data.name;
        window.location.href = 'projects.html?category#'+ name;
    });

    // ================= echarts end ====================

    
}

// This is the entry point from index.html and about.html

function buildFrontPage() {
    renderFrontPage({}, null)
}



// ------- Account creation chart function -------- \\

function drawAccountCreation(json) {
    var i;
    var j;
    var narr = [];
    var max = 0;
    var jsort = [];
    for (j in json) {
        jsort.push(j);
    }

    jsort.sort();
    var c = 0;
    for (i in jsort) {
        i = jsort[i];
        var entry = json[i];
        var arr = i.split("-");
        var d = new Date(parseInt(arr[0]), parseInt(arr[1]), 1);
        c += entry;
        narr.push([i, entry, c]);
        max = (max < entry) ? entry : max;
    }

    var chartDom = document.createElement('div');
    chartDom.style = "float: left; width: 1160px; height: 450px;";
    chartDom.setAttribute("id", 'accountchart');
    var contents = document.getElementById('accounts') || document.getElementById('contents');
    contents.innerHTML = document.getElementById('accounts') ? "" : "<h1>Graphs</h1>";
    contents.appendChild(chartDom);

    // ================= echarts start ==================
    
    var myChart = echarts.init(chartDom, null, {width: 1160, height: 450});

    var months = []; // x-axis
    var newAccounts = [];
    var current = [];

    // pre-generated tooltips
    var tips = [[],[],[]]; // indexed by series index and data index

    // extract the data for echarts
    for (d in narr) {
        var e = narr[d];
        months.push(e[0]);
        newAccounts.push(e[1]);
        current.push(e[2]);
    }
    var option = {
        title: {
            text: "Account creation timeline",
            left: 125, // should agree with left below
        },
        legend: {
            top: 25, // so does not overwrite title
            left: 125, // should agree with left above
        },
        tooltip: {
            type: 'item',
        },
        xAxis: [
            {
                type: 'category',
                axisTick: {
                    alignWithLabel: true
                },
                axisLabel: {
                    rotate: 30
                },
                data: months
            }
        ],
        yAxis: [
            {
                type: 'value',
                name: 'New accounts',
                nameTextStyle: {
                    fontStyle: 'italic',
                    fontSize: 15,
                },
                nameLocation: 'middle',
                nameGap: 50,
                // min: 0,
                // max: 200,
            },
            {
                type: 'value',
                name: 'Total number of accounts',
                nameTextStyle: {
                    fontStyle: 'italic',
                    fontSize: 15,
                },
                nameLocation: 'middle',
                position: 'right',
                nameGap: 50,
                // min: 0,
                // max: 15000,
            }
        ],
        series: [
            {
                name: 'New accounts',
                type: 'bar',
                barWidth: 1,
                yAxisIndex: 0,
                data: newAccounts
            },
            {
                name: 'Total number of accounts',
                type: 'line',
                showAllSymbol: true, // ensure all points have tooltips
                itemStyle: {
                    opacity: 0 // don't want circles showing
                },
                yAxisIndex: 1,
                data: current
            }
        ],

        // Same colours as Google charts
        color: ['#3366CC', '#DC3912', '#FF9900']
    };
    myChart.setOption(option);

    // ================= echarts end ==================

}

// called by graphs.html

function buildTimelines2() {
    GetAsyncJSON("json/foundation/accounts-evolution2.json", null, drawAccountCreation);
}


// ------------ Search feature for the site ------------\\

function searchProjects(str) {
    var obj = document.getElementById('contents');

    str = str.toLowerCase();
    // escape regex specials so searches like "C++" don't break the highlighting
    var estr = new RegExp(str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), "i");
    var mark = function (v) { return v.replace(estr, function (a) { return "<u style='color: #963;'>" + a + "</u>"; }); };
    var results = [];   // {href, name, kind, fields: [{key, val}]}

    // Committees: name, description and charter only
    for (var c in committees) {
        var com = committees[c], fields = [];
        [['name', 'name'], ['shortdesc', 'description'], ['charter', 'charter']].forEach(function (kf) {
            var v = com[kf[0]];
            if (typeof v == "string" && v.toLowerCase().indexOf(str) >= 0) fields.push({key: kf[1], val: mark(v)});
        });
        if (fields.length) results.push({href: 'committee.html?' + c, name: com.name + ' Committee', fields: fields});
    }

    // Projects: every text field
    for (var p in projects) {
        var project = projects[p], pf = [];
        for (var key in project) {
            if (typeof project[key] == "string") {
                var val = project[key].toLowerCase();
                if (val.indexOf(str) >= 0 && val.substr(0,1) != "{") pf.push({key: key, val: mark(project[key])});
            }
        }
        if (pf.length) results.push({href: 'project.html?' + p, name: project.name, fields: pf});
    }

    var title = "Search results for '" + str + "' (" + results.length + "):";
    obj.innerHTML = "";
    var h2 = document.createElement('h2');
    h2.appendChild(document.createTextNode(title));
    obj.appendChild(h2);
    results.sort(function(a,b) { return b.fields.length - a.fields.length });
    var ul = document.createElement('ul');
    results.forEach(function (r) {
        var html = "<h4><a href='" + r.href + "'>" + r.name + "</a> (" + r.fields.length + " hit(s)):</h4>";
        r.fields.forEach(function (f) { html += "<blockquote><b>" + f.key + ":</b> " + f.val + "</blockquote>"; });
        appendLiInnerHTML(ul, html);
    });
    if (results.length == 0) {
            obj.innerHTML += "No search results found";
    }
    obj.appendChild(ul);
}



// Key press monitoring for search field
function checkKeyPress(e, txt) {
    if (!e) e = window.event;
    var keyCode = e.keyCode || e.which;
    if (keyCode == '13' && txt.value) {
        // Go to a real URL (projects.html?search=...) rather than replacing
        // the current page in place, so the Back button returns to the
        // page the search was made from, and results can be bookmarked.
        location.href = '/projects.html?search=' + encodeURIComponent(txt.value);
    }
}


// ------------ Weave functions ------------\\

function weaveById(list,mapById) {
    for (var i in list) {
        var o = list[i];
        mapById[o.id] = o;
    }
}

function fixProjectName(project) {
    // fix attic and incubator project names if necessary
    // Safe to call more than once on the same object: the same project is
    // run through here at load time and again when its page is rendered.
    if (!project || !project.name) return project;
    if (project.pmc == "attic" && !/\(in the Attic\)$/.test(project.name)) {
        project.name += " (in the Attic)";
    } else if ((project.pmc == "incubator") && !project.name.match(/incubating/i)) {
        project.name += " (Incubating)";
    }
    return project;
}

// Add content by id to projects
function weaveInProjects(json, pfx) {
    if (!pfx) { pfx='' }
    for (p in json) {
        // Retired components (ATR status) are not listed anywhere; keep them
        // aside so an old link to one still gets a "retired" page.
        if (json[p] && json[p].status === 'retired') {
            retiredProjects[pfx+p] = fixProjectName(json[p]);
            if (!showRetired) continue;   // only the projects list can opt in
        }
        // Since podlings are loaded first, catalog entries take precedence
        projects[pfx+p] = fixProjectName(json[p]);
    }
}

function weaveInRetiredCommittees(json) {
    weaveById(json, retiredCommittees);
    var p;
    var projectsPmcs = {};
    for (p in projects) {
        projectsPmcs[projects[p].pmc] = p;
    }
}

function setCommittees(json, state) {
    weaveById(json, committees);
    var c;
    for (c in json) {
        c = json[c];
        // committeesByName = { name -> committee }
        committeesByName[c.name] = c;
    }
    if (state) {
        state();
    }
}

// Render releases using datatables
function renderReleases(releases) {
    var arr = [];
    for (p in releases) {
        var releasedata = releases[p];

        for (filename in releasedata) {
            var date = releasedata[filename];
            // Shove the result into a row
            arr.push([ p, p, date, filename]);
        }
    }

    // Construct the data table
    $('#contents2').html( '<table cellpadding="0" cellspacing="0" border="0" class="display" id="releases"></table>' );

    $('#releases').dataTable( {
        "data": arr,
        "order": [[2, "desc"]],   // newest releases first
        "columns": [
            { "title": "ID", "visible": false },
            { "title": "Name" },
            { "title": "Date" },
            { "title": "Release name" }
        ],
        "fnRowCallback": function( nRow, aData, iDisplayIndex, iDisplayIndexFull) {
                    jQuery(nRow).attr('id', aData[0]);
                    jQuery(nRow).css("cursor", "pointer");
                    return nRow;
                }
    } );

    $('#releases tbody').on('click', 'tr', function () {
        var name = $(this).attr('id').replace("incubator-","");
        location.href = `https://${name}.apache.org/`;
    } );
}

// Generate a 'Link to here' pop-up marker
function linkToHere(id) {
    return "<a class='sectionlink' href='#"+id+"' title='Link to here'>&para;</a>"
}

// Called by releases.html

function buildReleases() {
    GetAsyncJSON("json/foundation/releases.json?" + Math.random(), null, renderReleases);
}

// ------------ Async data fetching ------------\\
// This function is the starter of every page, and preloads the needed files
// before running the final page renderer. This is roughly 1 mb of JSON, but as
// it gets cached after first run, it's not really a major issue.

function preloadEverything(callback) {
    // https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/String/startsWith
    if (!String.prototype.startsWith) {
        String.prototype.startsWith = function (searchString, position) {
            position = position || 0;
            return this.substr(position, searchString.length) === searchString;
        };
    }
    GetAsyncJSONArray([
        ["json/foundation/committees.json", "committees", setCommittees],
        ["json/foundation/groups.json", "groups", function(json) { unixgroups = json; }],
        ["json/foundation/people_name.json", "people", function(json) { people = json; }],
        ["json/foundation/podlings.json", "podlings", function(json) { podlings = json; weaveInProjects(json,'incubator-')}], // do this first
        ["json/foundation/projects.json", "projects", weaveInProjects], // so can replace with catalog data where it exists
        ["json/foundation/committees-retired.json", "retired committees", weaveInRetiredCommittees],
        ["json/foundation/podlings-history.json", "podlings history", function(json) { podlingsHistory = json; }],
        ["json/foundation/repositories.json", "repositories", function(json) { repositories = json; }]
        ],
        callback);
}
