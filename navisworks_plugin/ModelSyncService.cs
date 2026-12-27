using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.Navisworks.Api;
using nwColor = Autodesk.Navisworks.Api.Color;

namespace PipingQCPlugin
{
    public class ModelSyncReport
    {
        public int TotalIsos { get; set; }
        public int MatchedElements { get; set; }
        public int PassedCount { get; set; }
        public int WarningCount { get; set; }
        public int FailedCount { get; set; }
        public int UncheckedCount { get; set; }
    }

    /// <summary>
    /// Searches the active Navisworks 3D document by piping line_number, applies QC color overrides,
    /// highlights matched items, and saves a QC status viewpoint.
    /// </summary>
    public static class ModelSyncService
    {
        private static readonly string[] LinePropertyNames =
        {
            "Line Number",
            "LINE NUMBER",
            "LineNo",
            "LINE_NUMBER",
            "Line Tag",
            "Tag",
            "Name"
        };

        public static ModelSyncReport ApplyQcStatusColors(IEnumerable<NavisworksIsoItem> isos, bool saveViewpoint = true)
        {
            var report = new ModelSyncReport();
            var doc = Application.ActiveDocument;
            if (doc == null || doc.Models == null || doc.Models.Count == 0)
                return report;

            var isoByLine = new Dictionary<string, NavisworksIsoItem>(StringComparer.OrdinalIgnoreCase);
            foreach (var iso in isos)
            {
                report.TotalIsos++;
                if (iso.IsSuperseded || string.IsNullOrWhiteSpace(iso.LineNumber))
                    continue;
                isoByLine[iso.LineNumber.Trim()] = iso;
            }

            var passItems = new ModelItemCollection();
            var warnItems = new ModelItemCollection();
            var failItems = new ModelItemCollection();
            var uncheckedItems = new ModelItemCollection();
            var allMatched = new ModelItemCollection();

            foreach (var item in doc.Models.RootItemDescendantsAndSelf)
            {
                var lineTag = FindLineNumberProperty(item);
                if (string.IsNullOrWhiteSpace(lineTag))
                    continue;

                if (!isoByLine.TryGetValue(lineTag.Trim(), out var iso))
                    continue;

                allMatched.Add(item);
                report.MatchedElements++;

                if (!string.Equals(iso.Status, "processed", StringComparison.OrdinalIgnoreCase))
                {
                    uncheckedItems.Add(item);
                    report.UncheckedCount++;
                }
                else if (iso.ValidationPassRate >= 99.9)
                {
                    passItems.Add(item);
                    report.PassedCount++;
                }
                else if (iso.ValidationPassRate >= 50.0)
                {
                    warnItems.Add(item);
                    report.WarningCount++;
                }
                else
                {
                    failItems.Add(item);
                    report.FailedCount++;
                }
            }

            if (passItems.Count > 0)
                doc.Models.OverridePermanentColor(passItems, new nwColor(0.13, 0.77, 0.37)); // Green
            if (warnItems.Count > 0)
                doc.Models.OverridePermanentColor(warnItems, new nwColor(0.96, 0.62, 0.04)); // Amber
            if (failItems.Count > 0)
                doc.Models.OverridePermanentColor(failItems, new nwColor(0.94, 0.27, 0.27)); // Red
            if (uncheckedItems.Count > 0)
                doc.Models.OverridePermanentColor(uncheckedItems, new nwColor(0.61, 0.64, 0.69)); // Gray

            if (allMatched.Count > 0)
            {
                doc.CurrentSelection.Clear();
                doc.CurrentSelection.AddRange(allMatched);
            }

            if (saveViewpoint && allMatched.Count > 0)
            {
                var vpName = $"Piping QA/QC Sync ({DateTime.Now:yyyy-MM-dd HH:mm})";
                var savedVp = new SavedViewpoint(doc.CurrentViewpoint.ToViewpoint());
                savedVp.DisplayName = vpName;
                doc.SavedViewpoints.AddCopy(savedVp);
            }

            return report;
        }

        private static string FindLineNumberProperty(ModelItem item)
        {
            if (item?.PropertyCategories == null)
                return null;

            foreach (var category in item.PropertyCategories)
            {
                foreach (var propName in LinePropertyNames)
                {
                    var prop = category.Properties.FindPropertyByDisplayName(propName);
                    if (prop != null && prop.Value != null && !prop.Value.IsNone)
                    {
                        var val = prop.Value.ToDisplayString();
                        if (!string.IsNullOrWhiteSpace(val))
                            return val;
                    }
                }
            }
            return null;
        }
    }
}
