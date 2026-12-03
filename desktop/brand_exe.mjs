import { readFileSync, writeFileSync } from 'node:fs';
import { NtExecutable, NtExecutableResource } from 'pe-library';
import { Data, Resource } from 'resedit';

const [source, iconPath, output] = process.argv.slice(2);
const exe = NtExecutable.from(readFileSync(source), { ignoreCert: true });
const resources = NtExecutableResource.from(exe);
const groups = Resource.IconGroupEntry.fromEntries(resources.entries);
if (groups.length === 0) throw new Error('The Electron executable has no icon group');

const icon = Data.IconFile.from(readFileSync(iconPath));
for (const {id, lang} of groups) {
  Resource.IconGroupEntry.replaceIconsForResource(
    resources.entries, id, lang, icon.icons.map(entry => entry.data),
  );
}

for (const info of Resource.VersionInfo.fromEntries(resources.entries)) {
  for (const lang of info.getAllLanguagesForStringValues()) {
    info.setStringValues(lang, {FileDescription: 'MoveSight', ProductName: 'MoveSight'});
  }
  info.outputToResourceEntries(resources.entries);
}

resources.outputResource(exe);
const binary = exe.generate();
const check = NtExecutableResource.from(NtExecutable.from(binary));
const updated = Resource.IconGroupEntry.fromEntries(check.entries);
if (updated.length !== groups.length || updated.some(group => group.icons.length !== icon.icons.length)) {
  throw new Error('The generated executable has unexpected icon resources');
}
writeFileSync(output, Buffer.from(binary));
